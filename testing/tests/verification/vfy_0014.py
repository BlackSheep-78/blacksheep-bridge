"""VFY-0014 — Isolation wrong file marker detected."""
import run_legacy
import test_playbook
from run_legacy import *
from test_playbook import *

class Test(test_playbook.PlaybookTests):
    def test_isolation_wrong_file_marker_detected(self):
        original = run.Acceptance.management
    
        def wrong_marker(case, action, **fields):
            status, result = original(case, action, **fields)
            if action == 'read' and status == 200:
                result['content'] = base64.b64encode(b'wrong instance data').decode()
            return (status, result)
        with mock.patch.object(run.Acceptance, 'management', wrong_marker):
            self.assertFalse(self.run_isolation_case().wasSuccessful())
