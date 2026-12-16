"""VFY-0029 — Configured verification failure still runs all api cases."""
import run_legacy
import test_playbook
from run_legacy import *
from test_playbook import *

class Test(test_playbook.PlaybookTests):
    def test_configured_verification_failure_still_runs_all_api_cases(self):
        self.book['verification'] = {'tests': 'all'}
        with mock.patch('play.verify', return_value=1) as verification:
            self.assertEqual(self.run_book(), 1)
        verification.assert_called_once()
        report = json.loads(next((self.root / 'results' / 'summaries').glob('*.json')).read_text())
        self.assertEqual(len(report['tests']), case_count())
        combined = json.loads(next((self.root / 'results' / 'playbooks').glob('*.json')).read_text())
        self.assertEqual(combined['verification_exit_status'], 1)
        self.assertFalse(combined['successful'])
