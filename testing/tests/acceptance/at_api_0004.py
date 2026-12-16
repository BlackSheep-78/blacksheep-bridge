"""AT-API-0004 — Invalid view."""
import run_legacy
import test_playbook
from run_legacy import *
from test_playbook import *

class Test(run_legacy.Acceptance):
    def test_AT_API_0004_invalid_view(self):
        self.rejected(*self.request(query={'view': 'acceptance_invalid'}), 400)
