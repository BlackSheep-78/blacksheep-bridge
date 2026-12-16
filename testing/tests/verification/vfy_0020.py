"""VFY-0020 — Install failure false success detected."""
import run_legacy
import test_playbook
from run_legacy import *
from test_playbook import *

class Test(test_playbook.PlaybookTests):
    def test_install_failure_false_success_detected(self):
        original = run.Acceptance.wait_job
    
        def false_success(case, project, submission):
            job = original(case, project, submission)
            if project.endswith('-installer_failure'):
                job['state'] = 'succeeded'
            return job
        with mock.patch.object(run.Acceptance, 'wait_job', false_success):
            self.assertFalse(self.run_install_case().wasSuccessful())
