"""AT-API-0020 — Invalid authenticated requests."""
import run_legacy
import test_playbook
from run_legacy import *
from test_playbook import *

class Test(run_legacy.Acceptance):
    def test_AT_API_0020_invalid_authenticated_requests(self):
        bodies = (b'{invalid', b'null', b'[]', b'"string"', {}, {'operation': 'echo', 'message': 42}, {'operation': 'echo', 'message': None}, {'operation': 'echo', 'message': ['invalid']}, {'operation': 'echo', 'message': 'a' * 1001}, {'operation': 'unknown', 'message': 'acceptance'})
        headers = self.authenticated_headers()
        for index, body in enumerate(bodies):
            with self.subTest(example=index):
                self.rejected(*self.request(method='POST', headers=headers, body=body), 400)
