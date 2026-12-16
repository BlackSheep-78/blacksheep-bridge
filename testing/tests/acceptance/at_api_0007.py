"""AT-API-0007 — Socket."""
import run_legacy
import test_playbook
from run_legacy import *
from test_playbook import *

class Test(run_legacy.Acceptance):
    def test_AT_API_0007_socket(self):
        status, result = self.request(query={'test': 'socket'})
        self.assertEqual(status, 200)
        self.assertIs(result.get('ok'), True)
        self.assertEqual(result.get('scope'), 'Socket connectivity only; Python response not tested')
        steps = [row['step'] for row in result['trace'] if row.get('ok') is True]
        self.assertIn('python_socket_connected', steps)
        self.assertNotIn('python_echo_verified', steps)
