"""VFY-0021 — Install missing auto receipt detected."""
import run_legacy
import test_playbook
from run_legacy import *
from test_playbook import *

class Test(test_playbook.PlaybookTests):
    def test_install_missing_auto_receipt_detected(self):
        original = run.Acceptance.wait_job
    
        def missing(case, project, submission):
            job = original(case, project, submission)
            if project.endswith('-auto_test'):
                for receipt in self.root.glob('tested-*.json'):
                    receipt.unlink()
            return job
        with mock.patch.object(run.Acceptance, 'wait_job', missing):
            self.assertFalse(self.run_install_case().wasSuccessful())
