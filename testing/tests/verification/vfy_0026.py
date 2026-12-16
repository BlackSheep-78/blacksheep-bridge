"""VFY-0026 — Pull both profiles."""
import run_legacy
import test_playbook
from run_legacy import *
from test_playbook import *

class Test(test_playbook.PlaybookTests):
    def test_pull_both_profiles(self):
        for authoring in (True, False):
            with self.subTest(authoring=authoring):
                self.server.authoring = authoring
                self.server.pulled.clear()
                self.assertTrue(self.run_pull_case().wasSuccessful())
