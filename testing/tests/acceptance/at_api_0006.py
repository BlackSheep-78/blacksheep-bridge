"""AT-API-0006 — Unsupported method."""
import run_legacy
import test_playbook
from run_legacy import *
from test_playbook import *

class Test(run_legacy.Acceptance):
    def test_AT_API_0006_unsupported_method(self):
        self.rejected(*self.request(method='PUT'), 405)
