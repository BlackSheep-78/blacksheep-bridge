"""AT-API-0002 — Php health."""
import run_legacy
import test_playbook
from run_legacy import *
from test_playbook import *

class Test(run_legacy.Acceptance):
    def test_AT_API_0002_php_health(self):
        status, result = self.request(query={'test': 'php'})
        self.assertEqual(status, 200)
        self.assertIs(result.get('ok'), True)
        self.assertEqual(result.get('service'), 'blacksheep-bridge-php')
