"""VFY-0005 — Backend failures."""
import run_legacy
import test_playbook
from run_legacy import *
from test_playbook import *

class Test(test_playbook.PlaybookTests):
    def test_backend_failures(self):
        self.assertTrue(self.run_failure_case().wasSuccessful())
