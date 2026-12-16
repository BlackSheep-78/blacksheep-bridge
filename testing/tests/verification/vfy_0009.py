"""VFY-0009 — Worker commit conflicts."""
import run_legacy
import test_playbook
from run_legacy import *
from test_playbook import *

class Test(test_playbook.PlaybookTests):
    def test_worker_commit_conflicts(self):
        run.Acceptance.url = self.url
        result = unittest.TextTestRunner(stream=io.StringIO()).run(unittest.TestSuite([run.Acceptance('test_AT_API_0040_commit_conflicts')]))
        self.assertTrue(result.wasSuccessful())
