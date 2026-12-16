"""AT-API-0005 — Missing token."""
import run_legacy
import test_playbook
from run_legacy import *
from test_playbook import *

class Test(run_legacy.Acceptance):
    def test_AT_API_0005_missing_token(self):
        self.rejected(*self.request(method='POST', body={'operation': 'echo', 'message': 'acceptance'}), 401)
