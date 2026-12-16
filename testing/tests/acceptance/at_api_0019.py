"""AT-API-0019 — Authenticated echo."""
import run_legacy
import test_playbook
from run_legacy import *
from test_playbook import *

class Test(run_legacy.Acceptance):
    def test_AT_API_0019_authenticated_echo(self):
        message = 'Authenticated echo — café & ação'
        status, result = self.request(method='POST', headers=self.authenticated_headers(), body={'operation': 'echo', 'message': message})
        self.assertEqual(status, 200)
        self.assertIs(result.get('ok'), True)
        self.assertEqual(result.get('service'), 'blacksheep-bridge-python')
        self.assertEqual(result.get('message'), message)
        steps = [r['step'] for r in result['trace'] if r.get('ok') is True]
        self.assertIn('token_validated', steps)
        self.assertIn('python_response_received', steps)
