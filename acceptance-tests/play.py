#!/usr/bin/env python3
"""Execute a JSON acceptance playbook. No third-party dependencies."""
import argparse
import datetime
import io
import json
import math
from pathlib import Path
import sys
import unittest
import urllib.parse
import uuid
from run import Acceptance
from history import RecordedResult, save_report

DEFAULT_RESULTS = Path.home() / '.local' / 'state' / 'blacksheep-bridge' / 'acceptance-results'

def load(path):
    value = json.loads(path.read_text(encoding='utf-8'))
    if not isinstance(value, dict) or value.get('schema_version') != 1:
        raise ValueError('Expected JSON object with schema_version 1: ' + str(path))
    return value


def plan(path, include_live=False):
    book = load(path)
    inventory = load(path.parent / book['inventory'])
    hosts = inventory['hosts']
    if not isinstance(hosts, dict) or not hosts:
        raise ValueError('Inventory must have a nonempty hosts object')
    selected = list(hosts) if book['hosts'] == 'all' else book['hosts']
    if not isinstance(selected, list) or not selected or len(set(selected)) != len(selected):
        raise ValueError('hosts must be all or a nonempty list of unique host names')
    names = unittest.defaultTestLoader.getTestCaseNames(Acceptance)
    by_id = {'-'.join(name.split('_')[1:4]): name for name in names}
    requested = list(by_id) if book['tests'] == 'all' else book['tests']
    if not isinstance(requested, list) or not requested or len(set(requested)) != len(requested):
        raise ValueError('tests must be all or a nonempty list of unique test IDs')
    unknown = set(requested) - set(by_id)
    if unknown:
        raise ValueError('Unknown test IDs: ' + ', '.join(sorted(unknown)))
    timeout, keep = book.get('timeout_seconds', 10), book.get('keep_details', 20)
    if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or not math.isfinite(timeout) or timeout <= 0:
        raise ValueError('timeout_seconds must be finite and positive')
    if type(keep) is not int or keep < 1:
        raise ValueError('keep_details must be a positive integer')
    targets, excluded = [], []
    for key in selected:
        if key not in hosts:
            raise ValueError('Unknown host: ' + str(key))
        host = hosts[key]
        if not isinstance(host, dict):
            raise ValueError('Invalid host: ' + str(key))
        environment, url = host.get('environment'), host.get('url')
        if environment not in ('dev', 'development', 'test', 'staging', 'live', 'production'):
            raise ValueError('Invalid environment for ' + key)
        if not isinstance(url, str):
            raise ValueError('Missing URL for ' + key)
        parsed = urllib.parse.urlsplit(url)
        if parsed.scheme not in ('http', 'https') or not parsed.hostname or parsed.query or parsed.fragment or parsed.username or parsed.password:
            raise ValueError('Invalid URL for ' + key)
        parsed.port  # Validate malformed port values before any request.
        if 'your-' in parsed.hostname.lower() or 'example.' in parsed.hostname.lower():
            raise ValueError('Replace placeholder URL for ' + key)
        commit = host.get('deployed_commit')
        if commit is not None and (not isinstance(commit, str) or len(commit) != 40 or any(c not in '0123456789abcdefABCDEF' for c in commit)):
            raise ValueError('Invalid deployed_commit for ' + key)
        if environment in ('live', 'production') and not include_live:
            excluded.append(key)
            continue
        targets.append((key, host))
    if not targets:
        raise ValueError('No hosts selected; use --include-live if you intended live hosts')
    return book, targets, excluded, [by_id[key] for key in requested], timeout, keep


def execute(path, root, include_live=False):
    book, targets, excluded, names, timeout, keep = plan(path, include_live)
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    if excluded:
        print('Excluded live hosts (use --include-live to include): ' + ', '.join(excluded))
    rows = []
    for key, host in targets:
        Acceptance.url, Acceptance.timeout = host['url'], timeout
        stream = io.StringIO()
        suite = unittest.TestSuite(Acceptance(name) for name in names)
        result = unittest.TextTestRunner(stream=stream, verbosity=0, resultclass=RecordedResult).run(suite)
        counts = {outcome: sum(row['outcome'] == outcome for row in result.records) for outcome in ('passed', 'failed', 'error')}
        row = {'host': key, 'environment': host['environment'], 'endpoint': host['url'],
               'deployed_commit': host.get('deployed_commit'), 'counts': counts, 'successful': result.wasSuccessful()}
        try:
            report = save_report(root, host['environment'], host['url'], host.get('deployed_commit'), result, keep)
            row['report'] = str(report)
        except (OSError, ValueError, KeyError) as error:
            row['successful'] = False
            row['report_error'] = str(error)
        rows.append(row)
        print('{}: {} passed, {} failed, {} errors{}'.format(key, counts['passed'], counts['failed'], counts['error'], ' (report save failed)' if 'report_error' in row else ''))
        # Continue to the next host even when this host has assertion/connection errors.
    summary = {'schema_version': 1, 'playbook': book.get('name', path.stem),
               'completed_at': datetime.datetime.now(datetime.timezone.utc).isoformat(),
               'excluded_hosts': excluded, 'hosts': rows, 'successful': all(row['successful'] for row in rows)}
    folder = root / 'playbooks'
    folder.mkdir(parents=True, exist_ok=True)
    report = folder / (datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%S%fZ') + '-' + uuid.uuid4().hex + '.json')
    with report.open('x', encoding='utf-8') as stream:
        json.dump(summary, stream, indent=2)
        stream.write('\n')
    print('Combined summary: ' + str(report))
    return 0 if summary['successful'] else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--playbook', type=Path, default=Path(__file__).with_name('all-tests.json'))
    parser.add_argument('--include-live', action='store_true')
    parser.add_argument('--results-dir', type=Path, default=DEFAULT_RESULTS)
    args = parser.parse_args()
    try:
        return execute(args.playbook.resolve(), args.results_dir, args.include_live)
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.error(str(error))

if __name__ == '__main__':
    sys.exit(main())
