"""VFY-0022 — Standalone both profiles."""
import run_legacy
import test_playbook
from run_legacy import *
from test_playbook import *

class Test(test_playbook.PlaybookTests):
    def test_standalone_both_profiles(self):
        for authoring in (True, False):
            with self.subTest(authoring=authoring):
                self.server.authoring = authoring
                self.assertTrue(self.run_test_case().wasSuccessful())
