"""VFY-0045 — Push remote mismatch fails."""
import run_legacy
import test_playbook
from run_legacy import *
from test_playbook import *

class Test(test_playbook.PlaybookTests):
    def test_push_remote_mismatch_fails(self):
        self.server.git_committed = True
        run.Acceptance.url = self.url
        wrong_tip = subprocess.CompletedProcess(['git', 'ls-remote'], 0, stdout='{}\trefs/heads/main\n'.format('4' * 40), stderr='')
        with mock.patch.object(run.subprocess, 'run', return_value=wrong_tip):
            result = unittest.TextTestRunner(stream=io.StringIO(), resultclass=history.RecordedResult).run(unittest.TestSuite([run.Acceptance('test_AT_API_0041_git_push')]))
        self.assertFalse(result.wasSuccessful())
        self.assertEqual(result.records[0]['outcome'], 'failed')
