"""AT-API-0036 — Live file denial."""
import run_legacy
import test_playbook
from run_legacy import *
from test_playbook import *

class Test(run_legacy.Acceptance):
    def test_AT_API_0036_live_file_denial(self):
        status, discovery = self.request()
        self.assertEqual(status, 200)
        if discovery['environment'] not in ('live', 'production'):
            self.skipTest('Live filesystem denial applies only to live/production instances')
        management = next((r for r in discovery['requests'] if r.get('header') == 'X-Bridge-Deploy-Token'))
        actions = ('list', 'scan', 'read', 'search', 'write', 'mkdir')
        self.assertFalse(set(actions) & set(management['actions']))
        probe = 'acceptance-denial-probe-' + uuid.uuid4().hex
        for action in actions:
            with self.subTest(action=action):
                status, result = self.management(action, path=probe, query='acceptance', content='denial probe', create=True)
                self.rejected(status, result, 400)
                self.assertNotIn('deployment_socket_connected', [r['step'] for r in result.get('trace', [])])
