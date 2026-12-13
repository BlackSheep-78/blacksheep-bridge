"""Local execution-layer checks; never contacts configured public hosts."""
import contextlib
import http.server
import io
import json
from pathlib import Path
import tempfile
import threading
import unittest
import urllib.parse
from play import execute, plan

class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args): pass
    def reply(self, status, value):
        self.send_response(status)
        self.send_header('Content-Type', 'application/json')
        self.end_headers()
        self.wfile.write(json.dumps(value).encode())
    def do_GET(self):
        query = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
        if not query: self.reply(200, {'ok': True, 'api': 'Blacksheep Bridge', 'diagnostics': {'method': 'GET'}, 'requests': []})
        elif query.get('test') == ['php']: self.reply(200, {'ok': True, 'service': 'blacksheep-bridge-php'})
        else: self.reply(400, {'ok': False, 'error': 'Invalid request'})
    def do_POST(self): self.reply(401, {'ok': False, 'error': 'Missing token'})
    def do_PUT(self): self.reply(405, {'ok': False, 'error': 'Unsupported method'})

class PlaybookTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.url = 'http://127.0.0.1:{}/'.format(self.server.server_port)
        self.hosts = {'dev': {'environment': 'dev', 'url': self.url}, 'live': {'environment': 'live', 'url': self.url}}
        self.book = {'schema_version': 1, 'name': 'fixture', 'inventory': 'inventory.json', 'hosts': 'all', 'tests': 'all', 'keep_details': 2, 'timeout_seconds': 0.1}
        self.path = self.root / 'book.json'
    def write(self):
        (self.root / 'inventory.json').write_text(json.dumps({'schema_version': 1, 'hosts': self.hosts}))
        self.path.write_text(json.dumps(self.book))
    def run_book(self, include_live=False):
        self.write()
        with contextlib.redirect_stdout(io.StringIO()):
            return execute(self.path, self.root / 'results', include_live)
    def test_all_cases_default_dev(self):
        self.assertEqual(self.run_book(), 0)
        report = json.loads(next((self.root / 'results' / 'summaries').glob('*.json')).read_text())
        self.assertEqual(len(report['tests']), 6)
        self.assertTrue(all(row['outcome'] == 'passed' for row in report['tests']))
        summary = json.loads(next((self.root / 'results' / 'playbooks').glob('*.json')).read_text())
        self.assertEqual(summary['excluded_hosts'], ['live'])
    def test_include_live_and_separate_history(self):
        self.assertEqual(self.run_book(True), 0)
        self.assertEqual(len(list((self.root / 'results' / 'summaries').glob('*.json'))), 2)
    def test_unreachable_host_continues(self):
        self.hosts = {'offline': {'environment': 'dev', 'url': 'http://127.0.0.1:0/'}, **self.hosts}
        self.assertEqual(self.run_book(), 1)
        report = json.loads(next((self.root / 'results' / 'playbooks').glob('*.json')).read_text())
        self.assertEqual(report['hosts'][0]['counts']['error'], 6)
        self.assertEqual(report['hosts'][1]['counts']['passed'], 6)
    def test_select_test_and_host(self):
        self.book.update(hosts=['dev'], tests=['AT-API-0002'])
        self.assertEqual(self.run_book(), 0)
        report = json.loads(next((self.root / 'results' / 'summaries').glob('*.json')).read_text())
        self.assertEqual([r['test_id'] for r in report['tests']], ['AT-API-0002'])
    def test_unknown_id_rejected(self):
        self.book['tests'] = ['AT-API-9999']; self.write()
        with self.assertRaises(ValueError): plan(self.path)
    def test_unknown_host_rejected(self):
        self.book['hosts'] = ['missing']; self.write()
        with self.assertRaises(ValueError): plan(self.path)
    def test_placeholder_rejected(self):
        self.hosts['dev']['url'] = 'https://YOUR-DEV-HOST/'; self.write()
        with self.assertRaises(ValueError): plan(self.path)
    def test_bad_options_rejected(self):
        for field, value in [('keep_details', 0), ('timeout_seconds', -1), ('timeout_seconds', float('nan'))]:
            with self.subTest(field=field, value=value):
                original = self.book[field]; self.book[field] = value; self.write()
                with self.assertRaises(ValueError): plan(self.path)
                self.book[field] = original
    def test_retention_and_regression(self):
        self.book['tests'] = ['AT-API-0001']
        self.assertEqual(self.run_book(), 0)
        # Same endpoint now returns an invalid discovery identity.
        original = Handler.do_GET
        try:
            Handler.do_GET = lambda server: server.reply(200, {'ok': False})
            self.assertEqual(self.run_book(), 1)
        finally: Handler.do_GET = original
        reports = sorted((self.root / 'results' / 'summaries').glob('*.json'))
        self.assertTrue(json.loads(reports[-1].read_text())['tests'][0]['regression'])
        self.assertEqual(self.run_book(), 0)
        self.assertEqual(len(list((self.root / 'results' / 'summaries').glob('*.json'))), 3)
        self.assertEqual(len(list((self.root / 'results' / 'details').glob('*.json'))), 2)

if __name__ == '__main__': unittest.main()
