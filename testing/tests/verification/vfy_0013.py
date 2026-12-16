"""VFY-0013 — Isolation shared job store detected."""
import run_legacy
import test_playbook
from run_legacy import *
from test_playbook import *

class Test(test_playbook.PlaybookTests):
    def test_isolation_shared_job_store_detected(self):
        self.peer_server.fixture_jobs = self.server.fixture_jobs
        self.assertFalse(self.run_isolation_case().wasSuccessful())
