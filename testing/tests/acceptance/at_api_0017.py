"""AT-API-0017 — Invalid diagnostic token."""
import run_legacy
import test_playbook
from run_legacy import *
from test_playbook import *

class Test(run_legacy.Acceptance):
    def test_AT_API_0017_invalid_diagnostic_token(self):
        status, result = self.request(method='POST', headers={'X-Bridge-Token': 'acceptance-invalid-' + uuid.uuid4().hex}, body={'operation': 'echo', 'message': 'Must not reach Python'})
        self.rejected(status, result, 401)
        self.assertNotIn('token_validated', [r['step'] for r in result.get('trace', [])])
        self.assertNotIn('python_socket_connected', [r['step'] for r in result.get('trace', [])])
