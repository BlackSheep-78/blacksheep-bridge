#!/usr/bin/env python3
"""Execute a JSON acceptance playbook. No third-party dependencies."""
import argparse
import datetime
import io
import importlib
import json
import math
import os
import re
from pathlib import Path
import sys
import unittest
import urllib.parse
import uuid
from run import Acceptance
from fixtures import file_fixtures
from history import RecordedResult, save_report, secure_output, redact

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


def test_description(name):
    method = getattr(Acceptance, name)
    return (method.__doc__ or ' '.join(name.split('_')[4:])).strip().splitlines()[0]


class ConsoleTable:
    """Fixed visible widths; ANSI escapes never participate in padding."""
    def __init__(self, targets, color='auto', stream=None):
        self.stream = stream or sys.stdout
        self.color = color == 'always' or (color == 'auto' and not os.environ.get('NO_COLOR') and self.stream.isatty())
        self.aliases = {key: str(host.get('alias') or key) for key, host in targets}
        self.widths = (min(20, max([4] + [len(a) for a in self.aliases.values()])), 16, 48, 8)

    def line(self, values, tone=None):
        cells = []
        for value, width in zip(values, self.widths):
            value = ' '.join(str(value).split())
            if len(value) > width:
                value = value[:width - 3] + '...'
            cells.append(value.ljust(width))
        if self.color and tone:
            cells[-1] = '\033[' + tone + 'm' + cells[-1] + '\033[0m'
        print('  '.join(cells).rstrip(), file=self.stream, flush=True)

    def header(self):
        self.line(('HOST', 'TEST ID', 'DESCRIPTION', 'RESULT'))
        self.line(tuple('-' * width for width in self.widths))

    def result_row(self, key, test_id, description, outcome, details=None):
        label, tone = {'passed': ('OK', '32'), 'failed': ('FAIL', '31'),
                       'error': ('ERROR', '31'), 'skipped': ('SKIP', '33'),
                       'planned': ('NOT RUN', '33')}[outcome]
        self.line((self.aliases[key], test_id, description, label), tone)
        if details:
            print('  ' + ' '.join(str(details).split()), file=self.stream, flush=True)

    def row(self, key, name, outcome, details=None):
        self.result_row(key, '-'.join(name.split('_')[1:4]), test_description(name), outcome, details)


def verification_catalog():
    text = (Path(__file__).parent / 'docs' / 'TESTS.md').read_text(encoding='utf-8')
    rows = re.findall(r'^\| (VFY-\d{4}) \| `([^`]+)` \|', text, re.MULTILINE)
    if not rows or len({identifier for identifier, source in rows}) != len(rows) or len({source for identifier, source in rows}) != len(rows):
        raise ValueError('TESTS.md verification registry is missing or has duplicate IDs')
    return {source: identifier for identifier, source in rows}


@secure_output
def verify(root, color='auto', suite=None):
    """Display local verification with the same table as deployed checks."""
    catalog = None
    if suite is None:
        module = importlib.import_module('test_playbook')
        suite = unittest.TestLoader().loadTestsFromModule(module)
        catalog = verification_catalog()
    table = ConsoleTable([('local', {'alias': 'local'})], color)
    print('Local verification')
    table.header()
    rows = []
    class VerificationResult(unittest.TestResult):
        def startTest(self, test):
            super().startTest(test)
            self.prior_failures, self.prior_errors = len(self.failures), len(self.errors)
            self.prior_skips = len(self.skipped)
        def _exc_info_to_string(self, err, test):
            return redact(super()._exc_info_to_string(err, test))
        def stopTest(self, test):
            details = None
            if len(self.errors) > self.prior_errors:
                outcome, details = 'error', self.errors[-1][1]
            elif len(self.failures) > self.prior_failures:
                outcome, details = 'failed', self.failures[-1][1]
            elif len(self.skipped) > self.prior_skips:
                outcome, details = 'skipped', self.skipped[-1][1]
            else:
                outcome = 'passed'
            identifier = catalog[test.id()] if catalog is not None else 'VFY-{:04d}'.format(len(rows) + 1)
            description = test._testMethodName[5:] if test._testMethodName.startswith('test_') else test._testMethodName
            description = description.replace('_', ' ')
            row = {'test_id': identifier, 'source_id': test.id(), 'description': description, 'outcome': outcome}
            if details:
                row['details'] = redact(details)
            rows.append(row)
            table.result_row('local', identifier, description, outcome, details.strip().splitlines()[-1] if details else None)
            super().stopTest(test)
    result = VerificationResult()
    suite.run(result)
    counts = {outcome: sum(row['outcome'] == outcome for row in rows) for outcome in ('passed', 'failed', 'error', 'skipped')}
    print('Verification: {passed} OK, {failed} failed, {error} errors, {skipped} skipped'.format(**counts))
    successful = result.wasSuccessful()
    folder = Path(root) / 'verification'
    folder.mkdir(parents=True, exist_ok=True)
    report = folder / (uuid.uuid4().hex + '.json')
    with report.open('x', encoding='utf-8') as stream:
        json.dump(redact({'tests': rows, 'counts': counts, 'successful': successful}), stream, indent=2)
    print('Verification report: ' + str(report))
    return 0 if successful else 1


@secure_output
def execute(path, root, include_live=False, group=None, dry_run=False, color='auto'):
    book, targets, excluded, names, timeout, keep = plan(path, include_live, group)
    verification = book.get('verification')
    if verification is not None and verification != {'tests': 'all'}:
        raise ValueError('verification must select tests: all')
    execution_id = uuid.uuid4().hex
    execution_plan = [{'host_id': key, 'test_id': '-'.join(n.split('_')[1:4])}
                      for key, host in targets for n in host['_test_names']]
    table = ConsoleTable(targets, color)
    if dry_run:
        if verification:
            local_table = ConsoleTable([('local', {})], color)
            print('Local verification plan')
            local_table.header()
            for source, identifier in verification_catalog().items():
                local_table.result_row('local', identifier, source.rsplit('.', 1)[-1].replace('test_', '', 1).replace('_', ' '), 'planned')
        table.header()
        for key, host in targets:
            for name in host['_test_names']:
                table.row(key, name, 'planned')
        if excluded:
            print('Excluded live hosts: ' + ', '.join(excluded))
        print('Dry run: {} verification checks + {} AT-API cases planned; no requests sent or reports saved.'.format(len(verification_catalog()) if verification else 0, len(execution_plan)))
        return 0
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    if excluded:
        print('Excluded live hosts (use --include-live to include): ' + ', '.join(excluded))
    verification_status = verify(root, color) if verification else None
    table.header()
    rows = []
    for key, host in targets:
        Acceptance.url, Acceptance.timeout = host['url'], timeout
        Acceptance.token_env = host.get('token_env', 'BRIDGE_TEST_TOKEN')
        stream = io.StringIO()
        suite = unittest.TestSuite(Acceptance(name) for name in host['_test_names'])
        class DisplayResult(RecordedResult):
            def stopTest(self, test):
                super().stopTest(test)
                # Subtest failures are recorded by stopTest; ordinary outcomes earlier.
                record = self.records[-1] if self.records else None
                if record:
                    detail = record.get('reason')
                    if record.get('details'):
                        detail = record['details'].strip().splitlines()[-1]
                    table.row(key, test._testMethodName, record['outcome'], detail)
        with file_fixtures(host['url'], Acceptance):
            result = unittest.TextTestRunner(stream=stream, verbosity=0, resultclass=DisplayResult).run(suite)
        counts = {outcome: sum(row['outcome'] == outcome for row in result.records) for outcome in ('passed', 'failed', 'error', 'skipped')}
        row = {'run_id': execution_id, 'host': key, 'environment': host['environment'], 'endpoint': host['url'],
               'deployed_commit': host.get('deployed_commit'), 'counts': counts, 'successful': result.wasSuccessful()}
        try:
            report = save_report(root, host['environment'], host['url'], host.get('deployed_commit'), result, keep, execution_id, key)
            row['report'] = str(report)
        except (OSError, ValueError, KeyError) as error:
            row['successful'] = False
            row['report_error'] = str(error)
        rows.append(row)
        print('{}: {} passed, {} failed, {} errors, {} skipped{}'.format(key, counts['passed'], counts['failed'], counts['error'], counts['skipped'], ' (report save failed)' if 'report_error' in row else ''))
        # Continue to the next host even when this host has assertion/connection errors.
    summary = {'schema_version': 2, 'run_id': execution_id, 'plan': execution_plan, 'playbook': book.get('name', path.stem),
               'completed_at': datetime.datetime.now(datetime.timezone.utc).isoformat(),
               'excluded_hosts': excluded, 'hosts': rows, 'verification_exit_status': verification_status, 'successful': verification_status in (None, 0) and all(row['successful'] for row in rows)}
    folder = root / 'playbooks'
    folder.mkdir(parents=True, exist_ok=True)
    report = folder / (datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%S%fZ') + '-' + uuid.uuid4().hex + '.json')
    with report.open('x', encoding='utf-8') as stream:
        json.dump(redact(summary), stream, indent=2)
        stream.write('\n')
    totals = {outcome: sum(row['counts'][outcome] for row in rows) for outcome in ('passed', 'failed', 'error', 'skipped')}
    print('Total: {passed} OK, {failed} failed, {error} errors, {skipped} skipped'.format(**totals))
    print('Combined summary: ' + str(report))
    return 0 if summary['successful'] else 1


@secure_output
def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--verify', action='store_true', help='Run local verification checks with the result table')
    parser.add_argument('--playbook', type=Path, default=Path(__file__).with_name('all-tests.json'))
    parser.add_argument('--include-live', action='store_true')
    parser.add_argument('--group', help='Named recipe from the playbook')
    parser.add_argument('--dry-run', action='store_true', help='Print execution table without HTTP requests or reports')
    parser.add_argument('--color', choices=('auto', 'always', 'never'), default='auto', help='Terminal result colors (auto respects NO_COLOR)')
    parser.add_argument('--results-dir', type=Path, default=DEFAULT_RESULTS)
    args = parser.parse_args()
    try:
        if args.verify:
            if args.group or args.dry_run or args.include_live:
                parser.error('--verify runs local checks only; omit group, dry-run and include-live')
            return verify(args.results_dir, args.color)
        return execute(args.playbook.resolve(), args.results_dir, args.include_live, args.group, args.dry_run, args.color)
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.error(str(error))

if __name__ == '__main__':
    sys.exit(main())
