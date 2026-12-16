"""VFY-0024 — Standalone failed receipt detected."""
import run_legacy
import test_playbook
from run_legacy import *
from test_playbook import *

class Test(test_playbook.PlaybookTests):
    def test_standalone_failed_receipt_detected(self):
        original = run.Acceptance.wait_job
    
        def false_receipt(case, project, submission):
            job = original(case, project, submission)
            if project.endswith('-failing'):
                (self.root / ('tested-' + project + '-' + '5' * 40 + '.json')).write_text('{}')
            return job
        with mock.patch.object(run.Acceptance, 'wait_job', false_receipt):
            self.assertFalse(self.run_test_case().wasSuccessful())
