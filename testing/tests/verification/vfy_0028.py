"""VFY-0028 — Pull lost work is detected."""
import run_legacy
import test_playbook
from run_legacy import *
from test_playbook import *

class Test(test_playbook.PlaybookTests):
    def test_pull_lost_work_is_detected(self):
    
        def lost(command, **kwargs):
            result = self.observe_git(command, **kwargs)
            if '/fixture/pull-dirty' in command and 'dirty' in self.server.pulled and ('hash-object' in command):
                result.stdout = '9' * 40
            return result
        with mock.patch.object(run.subprocess, 'run', side_effect=lost):
            self.assertFalse(self.run_pull_case().wasSuccessful())
