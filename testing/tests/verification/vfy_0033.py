"""VFY-0033 — Select test and host."""
import run_legacy
import test_playbook
from run_legacy import *
from test_playbook import *

class Test(test_playbook.PlaybookTests):
    def test_select_test_and_host(self):
        self.book.update(hosts=['dev'], tests=['AT-API-0002'])
        self.assertEqual(self.run_book(), 0)
        report = json.loads(next((self.root / 'results' / 'summaries').glob('*.json')).read_text())
        self.assertEqual([r['test_id'] for r in report['tests']], ['AT-API-0002'])
