"""AT-API-0008 — Full chain."""
import run_legacy
import test_playbook
from run_legacy import *
from test_playbook import *

class Test(run_legacy.Acceptance):
    def test_AT_API_0008_full_chain(self):
        self.verified_echo('chain', 'Acceptance full chain — George')
