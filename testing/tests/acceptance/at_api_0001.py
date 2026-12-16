"""AT-API-0001 — Discovery."""
import run_legacy
import test_playbook
from run_legacy import *
from test_playbook import *

class Test(run_legacy.Acceptance):
    def test_AT_API_0001_discovery(self):
        status, result = self.request()
        self.assertEqual(status, 200)
        self.assertIs(result.get('ok'), True)
        self.assertEqual(result.get('api'), 'Blacksheep Bridge')
        self.assertIn('GET', [result['diagnostics']['method']])
        self.assertIsInstance(result.get('requests'), list)
