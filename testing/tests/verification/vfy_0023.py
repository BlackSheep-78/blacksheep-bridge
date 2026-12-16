"""VFY-0023 — Standalone missing receipt detected."""
import run_legacy
import test_playbook
from run_legacy import *
from test_playbook import *

class Test(test_playbook.PlaybookTests):
    def test_standalone_missing_receipt_detected(self):
        original = run.Acceptance.wait_job
    
        def without_receipt(case, project, submission):
            job = original(case, project, submission)
            if project.endswith('-passing'):
                for receipt in self.root.glob('tested-*.json'):
                    receipt.unlink()
            return job
        with mock.patch.object(run.Acceptance, 'wait_job', without_receipt):
            self.assertFalse(self.run_test_case().wasSuccessful())
