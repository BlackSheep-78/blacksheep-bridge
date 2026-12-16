"""VFY-0046 — Live git actions denied."""
import run_legacy
import test_playbook
from run_legacy import *
from test_playbook import *

class Test(test_playbook.PlaybookTests):
    def test_live_git_actions_denied(self):
        self.server.authoring = False
        run.Acceptance.url = self.url
        result = unittest.TextTestRunner(stream=io.StringIO(), resultclass=history.RecordedResult).run(unittest.TestSuite([run.Acceptance('test_AT_API_0042_push_failures')]))
        self.assertTrue(result.wasSuccessful())
        self.assertEqual(result.records[0]['outcome'], 'passed')
