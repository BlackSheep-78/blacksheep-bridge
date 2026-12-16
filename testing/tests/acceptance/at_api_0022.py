"""AT-API-0022 — Allowed commands."""
import run_legacy
import test_playbook
from run_legacy import *
from test_playbook import *

class Test(run_legacy.Acceptance):
    def test_AT_API_0022_allowed_commands(self):
        status, discovery = self.request()
        self.assertEqual(status, 200)
        advertised = [r for r in discovery['requests'] if r.get('operation') == 'command']
        headers = self.authenticated_headers()
        if not advertised:
            self.rejected(*self.request(method='POST', headers=headers, body={'operation': 'command', 'command': 'pwd'}), 403)
            return
        commands = advertised[0]['required']['command']
        self.assertEqual(set(commands), {'pwd', 'whoami', 'uname -s', 'python3 --version'})
        for command in commands:
            with self.subTest(command=command):
                status, result = self.request(method='POST', headers=headers, body={'operation': 'command', 'command': command})
                self.assertEqual(status, 200)
                self.assertIs(result.get('ok'), True)
                self.assertEqual(result.get('service'), 'blacksheep-bridge-python')
                self.assertEqual(result.get('operation'), 'command')
                self.assertEqual(result.get('command'), command)
                self.assertEqual(result.get('exit_code'), 0)
                self.assertEqual(result.get('stderr'), '')
                self.assertIsInstance(result.get('stdout'), str)
                self.assertTrue(result['stdout'].strip())
                if command == 'pwd':
                    self.assertTrue(result['stdout'].strip().startswith('/'))
                if command == 'python3 --version':
                    self.assertRegex(result['stdout'], '^Python 3\\.')
