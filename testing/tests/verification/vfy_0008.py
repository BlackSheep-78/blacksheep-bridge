"""VFY-0008 — Worker recovery fixture."""
import run_legacy
import test_playbook
from run_legacy import *
from test_playbook import *

class Test(test_playbook.PlaybookTests):
    def test_worker_recovery_fixture(self):
        run.Acceptance.url = self.url
        result = unittest.TextTestRunner(stream=io.StringIO()).run(unittest.TestSuite([run.Acceptance('test_AT_API_0048_recovery_and_concurrency')]))
        self.assertTrue(result.wasSuccessful())
