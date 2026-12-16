"""VFY-0016 — Job wrong project detected."""
import run_legacy
import test_playbook
from run_legacy import *
from test_playbook import *

class Test(test_playbook.PlaybookTests):
    def test_job_wrong_project_detected(self):
        original = run.Acceptance.management
    
        def wrong_project(case, action, **fields):
            status, result = original(case, action, **fields)
            if action == 'status' and status == 200:
                result['job']['project'] = 'another-project'
            return (status, result)
        with mock.patch.object(run.Acceptance, 'management', wrong_project):
            self.assertFalse(self.run_job_case().wasSuccessful())
