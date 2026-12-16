"""VFY-0006 — Backend false success detected."""
import run_legacy
import test_playbook
from run_legacy import *
from test_playbook import *

class Test(test_playbook.PlaybookTests):
    def test_backend_false_success_detected(self):
        self.server.failure_codes['missing_config'] = 200
        self.assertFalse(self.run_failure_case().wasSuccessful())
