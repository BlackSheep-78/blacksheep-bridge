#!/usr/bin/env python3
"""Read-only HTTP acceptance cases. Python standard library only."""
import argparse
import json
import os
import sys
import unittest
from pathlib import Path
from history import RecordedResult, save_report
import urllib.error
import urllib.parse
import urllib.request

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None

class Acceptance(unittest.TestCase):
    url = ''
    timeout = 10

    def request(self, method='GET', query=None, body=None):
        url = self.url + ('?' + urllib.parse.urlencode(query) if query else '')
        headers = {'Accept': 'application/json'}
        data = None
        if body is not None:
            data = json.dumps(body).encode('utf-8')
            headers['Content-Type'] = 'application/json'
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            response = urllib.request.build_opener(NoRedirect).open(req, timeout=self.timeout)
        except urllib.error.HTTPError as error:
            response = error
        with response:
            status = response.code
            self.assertEqual(response.headers.get_content_type(), 'application/json')
            raw = response.read(1048577)
        self.assertLessEqual(len(raw), 1048576, 'Response exceeds 1 MiB')
        result = json.loads(raw)
        self.assertIsInstance(result, dict)
        return status, result

    def rejected(self, status, result, expected):
        self.assertEqual(status, expected)
        self.assertIs(result.get('ok'), False)
        self.assertIsInstance(result.get('error'), str)
        self.assertTrue(result['error'])

    def test_AT_API_0001_discovery(self):
        status, result = self.request()
        self.assertEqual(status, 200)
        self.assertIs(result.get('ok'), True)
        self.assertEqual(result.get('api'), 'Blacksheep Bridge')
        self.assertIn('GET', [result['diagnostics']['method']])
        self.assertIsInstance(result.get('requests'), list)

    def test_AT_API_0002_php_health(self):
        status, result = self.request(query={'test': 'php'})
        self.assertEqual(status, 200)
        self.assertIs(result.get('ok'), True)
        self.assertEqual(result.get('service'), 'blacksheep-bridge-php')

    def test_AT_API_0003_unknown_diagnostic(self):
        self.rejected(*self.request(query={'test': 'acceptance_nonexistent'}), 400)

    def test_AT_API_0004_invalid_view(self):
        self.rejected(*self.request(query={'view': 'acceptance_invalid'}), 400)

    def test_AT_API_0005_missing_token(self):
        self.rejected(*self.request(method='POST', body={'operation': 'echo', 'message': 'acceptance'}), 401)

    def test_AT_API_0006_unsupported_method(self):
        self.rejected(*self.request(method='PUT'), 405)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--url', default=os.environ.get('BRIDGE_BASE_URL'))
    parser.add_argument('--timeout', type=float, default=10)
    parser.add_argument('--case', help='Stable ID, e.g. AT-API-0001')
    parser.add_argument('--environment', required=True, help='Explicit environment label, e.g. development')
    parser.add_argument('--deployed-commit', help='Verified full commit hash actually deployed; omitted means unknown')
    parser.add_argument('--results-dir', default=str(Path.home() / '.local' / 'state' / 'blacksheep-bridge' / 'acceptance-results'))
    parser.add_argument('--keep-details', type=int, default=20)
    args = parser.parse_args()
    parsed = urllib.parse.urlsplit(args.url or '')
    if parsed.scheme not in ('http', 'https') or not parsed.netloc or parsed.query or parsed.fragment or parsed.username or parsed.password:
        parser.error('Supply --url or BRIDGE_BASE_URL: exact HTTP(S) endpoint, without credentials, query or fragment')
    if args.timeout <= 0:
        parser.error('--timeout must be positive')
    if args.keep_details < 1:
        parser.error('--keep-details must be positive')
    if args.deployed_commit and (len(args.deployed_commit) != 40 or any(c not in '0123456789abcdefABCDEF' for c in args.deployed_commit)):
        parser.error('--deployed-commit must be a full 40-character hexadecimal hash')
    Acceptance.url, Acceptance.timeout = args.url, args.timeout
    names = unittest.defaultTestLoader.getTestCaseNames(Acceptance)
    if args.case:
        names = [name for name in names if name.startswith('test_' + args.case.replace('-', '_') + '_')]
        if not names:
            parser.error('Unknown case ID')
    suite = unittest.TestSuite(Acceptance(name) for name in names)
    result = unittest.TextTestRunner(verbosity=2, resultclass=RecordedResult).run(suite)
    report = save_report(args.results_dir, args.environment, args.url, args.deployed_commit, result, args.keep_details)
    print('Saved run summary:', report)
    return 0 if result.wasSuccessful() else 1

if __name__ == '__main__':
    sys.exit(main())
