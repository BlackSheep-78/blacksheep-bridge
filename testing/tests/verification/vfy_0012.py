"""VFY-0012 — Isolation distinct instances."""
import run_legacy
import test_playbook
from run_legacy import *
from test_playbook import *

class Test(test_playbook.PlaybookTests):
    def test_isolation_distinct_instances(self):
        self.assertTrue(self.run_isolation_case().wasSuccessful())
