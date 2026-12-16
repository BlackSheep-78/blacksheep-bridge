"""VFY-0007 — Backend wrong error status detected."""
import run_legacy
import test_playbook
from run_legacy import *
from test_playbook import *

class Test(test_playbook.PlaybookTests):
    def test_backend_wrong_error_status_detected(self):
        self.server.failure_codes['malformed_management'] = 503
        self.assertFalse(self.run_failure_case().wasSuccessful())
