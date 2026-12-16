"""AT-API-0003 — Unknown diagnostic."""
import run_legacy
import test_playbook
from run_legacy import *
from test_playbook import *

class Test(run_legacy.Acceptance):
    def test_AT_API_0003_unknown_diagnostic(self):
        self.rejected(*self.request(query={'test': 'acceptance_nonexistent'}), 400)
