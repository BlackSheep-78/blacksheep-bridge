"""VFY-0019 — Install wrong commit detected."""
import run_legacy
import test_playbook
from run_legacy import *
from test_playbook import *

class Test(test_playbook.PlaybookTests):
    def test_install_wrong_commit_detected(self):
        original = run.Acceptance.wait_job
    
        def wrong_commit(case, project, submission):
            job = original(case, project, submission)
            if project.endswith('-auto_test'):
                job['commit'] = '9' * 40
            return job
        with mock.patch.object(run.Acceptance, 'wait_job', wrong_commit):
            self.assertFalse(self.run_install_case().wasSuccessful())
