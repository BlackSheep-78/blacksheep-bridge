"""AT-API-0009 — Ping."""
import run_legacy
import test_playbook
from run_legacy import *
from test_playbook import *

class Test(run_legacy.Acceptance):
    def test_AT_API_0009_ping(self):
        self.verified_echo('ping', 'Acceptance ping')
