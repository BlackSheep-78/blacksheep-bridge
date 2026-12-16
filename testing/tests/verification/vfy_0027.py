"""VFY-0027 — Pull false success is detected."""
import run_legacy
import test_playbook
from run_legacy import *
from test_playbook import *

class Test(test_playbook.PlaybookTests):
    def test_pull_false_success_is_detected(self):
    
        def unchanged(command, **kwargs):
            result = self.observe_git(command, **kwargs)
            if command[-2:] == ['rev-parse', 'HEAD']:
                result.stdout = '1' * 40
            return result
        with mock.patch.object(run.subprocess, 'run', side_effect=unchanged):
            self.assertFalse(self.run_pull_case().wasSuccessful())
