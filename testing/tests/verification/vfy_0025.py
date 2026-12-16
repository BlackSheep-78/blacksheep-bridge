"""VFY-0025 — Standalone wrong commit detected."""
import run_legacy
import test_playbook
from run_legacy import *
from test_playbook import *

class Test(test_playbook.PlaybookTests):
    def test_standalone_wrong_commit_detected(self):
        original = run.Acceptance.wait_job
    
        def wrong_commit(case, project, submission):
            job = original(case, project, submission)
            if project.endswith('-passing'):
                receipt = self.root / ('tested-' + project + '-' + '5' * 40 + '.json')
                recorded = json.loads(receipt.read_text())
                recorded['commit'] = '6' * 40
                receipt.write_text(json.dumps(recorded))
            return job
        with mock.patch.object(run.Acceptance, 'wait_job', wrong_commit):
            self.assertFalse(self.run_test_case().wasSuccessful())
