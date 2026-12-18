"""AT-API-0013 — Discovery contract."""
import run_legacy
import test_playbook
from run_legacy import *
from test_playbook import *

class Test(run_legacy.Acceptance):
    def test_AT_API_0013_discovery_contract(self):
        status, result = self.request(query={'view': 'json'})
        self.assertEqual(status, 200)
        self.assertIs(result.get('ok'), True)
        self.assertEqual(result.get('api'), 'Blacksheep Bridge')
        self.assertIsInstance(result.get('version'), str)
        self.assertTrue(result['version'])
        self.assertIn(result.get('environment'), ('dev', 'development', 'live', 'production', 'test', 'staging'))
        endpoint = result.get('deployment_endpoint')
        self.assertIsInstance(endpoint, str)
        self.assertTrue(endpoint)
        self.assertEqual(endpoint.rstrip('/'), self.url.rstrip('/'))
        self.assertEqual(result['authentication']['diagnostic_header'], 'X-Bridge-Token')
        self.assertEqual(result['authentication']['deployment_header'], 'X-Bridge-Deploy-Token')
        requests = result['requests']
        self.assertIsInstance(requests, list)
        self.assertTrue(requests)
        management = [r for r in requests if r.get('header') == 'X-Bridge-Deploy-Token']
        self.assertEqual(len(management), 1)
        self.assertEqual(management[0]['environment'], result['environment'])
        self.assertIsInstance(management[0]['actions'], list)
        trace = result['trace']
        self.assertTrue(trace)
        self.assertEqual(trace[0]['step'], 'php_reached')
        self.assertTrue(all((r.get('ok') is True for r in trace)))
        self.assertNotIn('python_echo_verified', [r['step'] for r in trace])
