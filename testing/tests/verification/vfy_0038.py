"""VFY-0038 — Retention and regression."""
import run_legacy
import test_playbook
from run_legacy import *
from test_playbook import *

class Test(test_playbook.PlaybookTests):
    def test_retention_and_regression(self):
        self.book['tests'] = ['AT-API-0001']
        self.assertEqual(self.run_book(), 0)
        original = Handler.do_GET
        try:
            Handler.do_GET = lambda server: server.reply(200, {'ok': False})
            self.assertEqual(self.run_book(), 1)
        finally:
            Handler.do_GET = original
        reports = sorted((self.root / 'results' / 'summaries').glob('*.json'))
        self.assertTrue(json.loads(reports[-1].read_text())['tests'][0]['regression'])
        self.assertEqual(self.run_book(), 0)
        self.assertEqual(len(list((self.root / 'results' / 'summaries').glob('*.json'))), 3)
        self.assertEqual(len(list((self.root / 'results' / 'details').glob('*.json'))), 2)
