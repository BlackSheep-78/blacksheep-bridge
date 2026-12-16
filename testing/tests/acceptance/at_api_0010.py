"""AT-API-0010 — Status."""
import run_legacy
import test_playbook
from run_legacy import *
from test_playbook import *

class Test(run_legacy.Acceptance):
    def test_AT_API_0010_status(self):
        self.verified_echo('status', 'Acceptance status')
