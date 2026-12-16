"""VFY-0017 — Job state regression detected."""
import run_legacy
import test_playbook
from run_legacy import *
from test_playbook import *

class Test(test_playbook.PlaybookTests):
    def test_job_state_regression_detected(self):
        original = run.Acceptance.management
    
        def regression(case, action, **fields):
            status, result = original(case, action, **fields)
            if action == 'status' and status == 200:
                count = self.server.job_polls[fields['job_id']]
                result['job']['state'] = 'running' if count == 1 else 'queued'
            return (status, result)
        with mock.patch.object(run.Acceptance, 'management', regression):
            self.assertFalse(self.run_job_case().wasSuccessful())
