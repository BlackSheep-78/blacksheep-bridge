"""VFY-0004 — Workflow wrong deployed file detected."""
import run_legacy
import test_playbook
from run_legacy import *
from test_playbook import *

class Test(test_playbook.PlaybookTests):
    def test_workflow_wrong_deployed_file_detected(self):
        original = run.Acceptance.wait_job
    
        def wrong_content(case, project, submission):
            job = original(case, project, submission)
            if job['action'] == 'install':
                (self.peer_server.workflow_checkout / 'workflow.txt').write_bytes(b'wrong deployed bytes')
            return job
        with mock.patch.object(run.Acceptance, 'wait_job', wrong_content):
            self.assertFalse(self.run_workflow_case().wasSuccessful())
