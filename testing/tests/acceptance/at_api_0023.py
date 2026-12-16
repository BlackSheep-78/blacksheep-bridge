"""AT-API-0023 — Command restrictions."""
import run_legacy
import test_playbook
from run_legacy import *
from test_playbook import *

class Test(run_legacy.Acceptance):
    def test_AT_API_0023_command_restrictions(self):
        status, discovery = self.request()
        self.assertEqual(status, 200)
        enabled = any((r.get('operation') == 'command' for r in discovery['requests']))
        commands = ('pwd; printf acceptance_probe', 'whoami && pwd', '$(pwd)', 'uname -s | cat', 'python3 --version\nwhoami', '', ['pwd'], None)
        for index, command in enumerate(commands):
            with self.subTest(example=index):
                status, result = self.request(method='POST', headers=self.authenticated_headers(), body={'operation': 'command', 'command': command})
                self.rejected(status, result, 400 if enabled else 403)
                steps = [r['step'] for r in result.get('trace', [])]
                self.assertNotIn('diagnostic_command_executed', steps)
                self.assertNotIn('request_sent_to_python', steps)
        if not enabled:
            self.rejected(*self.request(method='POST', headers=self.authenticated_headers(), body={'operation': 'command', 'command': 'pwd'}), 403)
