"""VFY-0003 — Workflow remote mismatch detected."""
import run_legacy
import test_playbook
from run_legacy import *
from test_playbook import *

class Test(test_playbook.PlaybookTests):
    def test_workflow_remote_mismatch_detected(self):
        wrong_tip = subprocess.CompletedProcess(['git', 'ls-remote'], 0, stdout='{}\trefs/heads/main\n'.format('0' * 40), stderr='')
        with mock.patch.object(run.subprocess, 'run', return_value=wrong_tip):
            self.assertFalse(self.run_workflow_case().wasSuccessful())
