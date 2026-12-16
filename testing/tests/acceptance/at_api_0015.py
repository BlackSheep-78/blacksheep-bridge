"""AT-API-0015 — Malformed parameters."""
import run_legacy
import test_playbook
from run_legacy import *
from test_playbook import *

class Test(run_legacy.Acceptance):
    def test_AT_API_0015_malformed_parameters(self):
        queries = ({'test[]': 'php'}, {'view[]': 'json'}, {'test': 'echo', 'message[]': 'bad'})
        for query in queries:
            with self.subTest(query=query):
                self.rejected(*self.request(query=query), 400)
