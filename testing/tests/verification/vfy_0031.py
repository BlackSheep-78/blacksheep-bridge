"""VFY-0031 — Include live and separate history."""
import run_legacy
import test_playbook
from run_legacy import *
from test_playbook import *

class Test(test_playbook.PlaybookTests):
    def test_include_live_and_separate_history(self):
        self.assertEqual(self.run_book(True), 0)
        self.assertEqual(len(list((self.root / 'results' / 'summaries').glob('*.json'))), 2)
