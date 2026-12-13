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
    if not isinstance(value, dict) or value.get('schema_version') not in (1, 2):
        raise ValueError('Expected JSON object with schema_version 1 or 2: ' + str(path))
    return value


def expand(selection, entities, groups, stack=()):
    """Resolve typed entity/group memberships, preserving order and removing duplicates."""
    if selection == 'all':
        return list(entities)
    if not isinstance(selection, list) or not selection:
        raise ValueError('Selection must be all or a nonempty list')
    result = []
    for member in selection:
        if not isinstance(member, str):
            raise ValueError('Group members must be strings')
        if member.startswith('@'):
            key = member[1:]
            if key in stack:
                raise ValueError('Group cycle: ' + ' -> '.join((*stack, key)))
            if key not in groups:
                raise ValueError('Unknown group: ' + key)
            values = expand(groups[key], entities, groups, (*stack, key))
        else:
            if member not in entities:
                raise ValueError('Unknown entity: ' + member)
            values = [member]
        for value in values:
            if value not in result:
                result.append(value)
    return result


def recipe_rows(key, recipes, stack=()):
    if key in stack:
        raise ValueError('Recipe cycle: ' + ' -> '.join((*stack, key)))
    if key not in recipes or not isinstance(recipes[key], list) or not recipes[key]:
        raise ValueError('Unknown or empty recipe: ' + key)
    rows = []
    for item in recipes[key]:
        if not isinstance(item, dict):
            raise ValueError('Recipe entries must be objects')
        if set(item) == {'group'}:
            rows.extend(recipe_rows(item['group'], recipes, (*stack, key)))
        elif set(item) == {'hosts', 'tests'}:
            rows.append(item)
        else:
            raise ValueError('Recipe entry needs hosts/tests or group')
    return rows


def plan(path, include_live=False, group=None):
    book = load(path)
    inventory = load(path.parent / book['inventory'])
    hosts = inventory['hosts']
    if not isinstance(hosts, dict) or not hosts:
        raise ValueError('Inventory must have a nonempty hosts object')
    names = unittest.defaultTestLoader.getTestCaseNames(Acceptance)
    by_id = {'-'.join(name.split('_')[1:4]): name for name in names}
    matrix = {}
    if book['schema_version'] == 2:
        definitions = book.get('groups', {})
        if not isinstance(definitions, dict):
            raise ValueError('groups must be an object')
        chosen = group or book.get('default_group', 'all')
        for entry in recipe_rows(chosen, book['recipes']):
            hs = expand(entry['hosts'], hosts, definitions.get('hosts', {}))
            ts = expand(entry['tests'], by_id, definitions.get('tests', {}))
            for h in hs:
                matrix.setdefault(h, [])
                for t in ts:
                    if t not in matrix[h]:
                        matrix[h].append(t)
        book = {**book, 'name': chosen}
        selected = list(matrix)
        requested = list(dict.fromkeys(t for ts in matrix.values() for t in ts))
    else:
        if group is not None:
            raise ValueError('--group requires schema_version 2')
        selected = list(hosts) if book['hosts'] == 'all' else book['hosts']
        requested = list(by_id) if book['tests'] == 'all' else book['tests']
    if not isinstance(selected, list) or not selected or len(set(selected)) != len(selected):
        raise ValueError('hosts must be all or a nonempty list of unique host names')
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
        targets.append((key, {**host, '_test_names': [by_id[t] for t in matrix.get(key, requested)]}))
    if not targets:
        raise ValueError('No hosts selected; use --include-live if you intended live hosts')
    return book, targets, excluded, [by_id[key] for key in requested], timeout, keep


def execute(path, root, include_live=False, group=None, dry_run=False):
    book, targets, excluded, names, timeout, keep = plan(path, include_live, group)
    execution_id = uuid.uuid4().hex
    execution_plan = [{'host_id': key, 'test_id': '-'.join(n.split('_')[1:4])}
                      for key, host in targets for n in host['_test_names']]
    if dry_run:
        print(json.dumps({'group': book.get('name'), 'excluded_hosts': excluded, 'plan': execution_plan}, indent=2))
        return 0
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    if excluded:
        print('Excluded live hosts (use --include-live to include): ' + ', '.join(excluded))
    rows = []
    for key, host in targets:
        Acceptance.url, Acceptance.timeout = host['url'], timeout
        stream = io.StringIO()
        suite = unittest.TestSuite(Acceptance(name) for name in host['_test_names'])
        result = unittest.TextTestRunner(stream=stream, verbosity=0, resultclass=RecordedResult).run(suite)
        counts = {outcome: sum(row['outcome'] == outcome for row in result.records) for outcome in ('passed', 'failed', 'error')}
        row = {'run_id': execution_id, 'host': key, 'environment': host['environment'], 'endpoint': host['url'],
               'deployed_commit': host.get('deployed_commit'), 'counts': counts, 'successful': result.wasSuccessful()}
        try:
            report = save_report(root, host['environment'], host['url'], host.get('deployed_commit'), result, keep, execution_id, key)
            row['report'] = str(report)
        except (OSError, ValueError, KeyError) as error:
            row['successful'] = False
            row['report_error'] = str(error)
        rows.append(row)
        print('{}: {} passed, {} failed, {} errors{}'.format(key, counts['passed'], counts['failed'], counts['error'], ' (report save failed)' if 'report_error' in row else ''))
        # Continue to the next host even when this host has assertion/connection errors.
    summary = {'schema_version': 2, 'run_id': execution_id, 'plan': execution_plan, 'playbook': book.get('name', path.stem),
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
    parser.add_argument('--group', help='Named recipe from the playbook')
    parser.add_argument('--dry-run', action='store_true', help='Print execution table without HTTP requests or reports')
    parser.add_argument('--results-dir', type=Path, default=DEFAULT_RESULTS)
    args = parser.parse_args()
    try:
        return execute(args.playbook.resolve(), args.results_dir, args.include_live, args.group, args.dry_run)
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.error(str(error))

if __name__ == '__main__':
    sys.exit(main())
