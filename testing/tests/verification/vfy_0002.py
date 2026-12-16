"""VFY-0002 — Workflow leaked token detected."""
import run_legacy
import test_playbook
from run_legacy import *
from test_playbook import *

class Test(test_playbook.PlaybookTests):
    def test_workflow_leaked_token_detected(self):
        original = run.Acceptance.request
    
        def leaked(case, **kwargs):
            status, result = original(case, **kwargs)
            if isinstance(result, dict):
                result['leaked'] = 'fixture-token'
            return (status, result)
        with mock.patch.object(run.Acceptance, 'request', leaked):
            self.assertFalse(self.run_workflow_case().wasSuccessful())
