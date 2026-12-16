"""VFY-0030 — All cases default dev."""
import run_legacy
import test_playbook
from run_legacy import *
from test_playbook import *

class Test(test_playbook.PlaybookTests):
    def test_all_cases_default_dev(self):
        self.assertEqual(self.run_book(), 0)
        report = json.loads(next((self.root / 'results' / 'summaries').glob('*.json')).read_text())
        self.assertEqual(len(report['tests']), case_count())
        self.assertTrue(all((row['outcome'] in ('passed', 'skipped') for row in report['tests'])))
        self.assertEqual(sum((row['outcome'] == 'skipped' for row in report['tests'])), 1)
        summary = json.loads(next((self.root / 'results' / 'playbooks').glob('*.json')).read_text())
        self.assertEqual(summary['excluded_hosts'], ['live'])
