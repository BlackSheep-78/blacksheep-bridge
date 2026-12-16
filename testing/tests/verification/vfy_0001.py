"""VFY-0001 — Complete workflow."""
import run_legacy
import test_playbook
from run_legacy import *
from test_playbook import *

class Test(test_playbook.PlaybookTests):
    def test_complete_workflow(self):
        self.assertTrue(self.run_workflow_case().wasSuccessful())
