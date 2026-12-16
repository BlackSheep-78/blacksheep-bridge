"""AT-API-0049 — Backend failures."""
import run_legacy
import test_playbook
from run_legacy import *
from test_playbook import *

class Test(run_legacy.Acceptance):
    def test_AT_API_0049_backend_failures(self):
        status, discovery = self.request()
        self.assertEqual(status, 200)
        self.assertIs(discovery.get('ok'), True)
        fixtures = json.loads(os.environ.get('BRIDGE_TEST_FAILURE_ENDPOINTS', '{}'))
        expected = {'missing_config': (503, None), 'invalid_config': (503, None), 'missing_token': (503, 'echo'), 'missing_management_token': (401, 'projects'), 'diagnostic_unavailable': (503, 'status'), 'management_unavailable': (503, 'projects'), 'diagnostic_timeout': (502, 'status'), 'management_timeout': (502, 'projects'), 'malformed_diagnostic': (502, 'status'), 'malformed_management': (502, 'projects')}
        self.assertEqual(set(fixtures), set(expected), 'Set BRIDGE_TEST_FAILURE_ENDPOINTS to ten preconfigured isolated failure endpoints')
        self.assertEqual(os.environ.get('BRIDGE_TEST_ALLOW_FIXTURES'), '1')
        for scenario, (code, operation) in expected.items():
            with self.subTest(scenario=scenario):
                config = fixtures[scenario]
                url = config.get('url', '')
                parsed = urllib.parse.urlsplit(url)
                self.assertIn(parsed.scheme, ('http', 'https'))
                self.assertTrue(parsed.netloc)
                self.assertFalse(parsed.username or parsed.password or parsed.query or parsed.fragment)
                self.assertNotEqual(url.rstrip('/'), self.url.rstrip('/'), 'Use isolated broken fixtures')
                endpoint = Acceptance('test_AT_API_0049_backend_failures')
                endpoint.url, endpoint.timeout = (url, max(self.timeout, 20))
                endpoint.token_env = config.get('token_env', self.token_env)
                if operation == 'projects':
                    response = endpoint.management('projects')
                elif operation == 'echo':
                    response = endpoint.request(method='POST', headers=endpoint.authenticated_headers(), body={'operation': 'echo', 'message': 'acceptance failure probe'})
                else:
                    response = endpoint.request(query={'test': operation} if operation else None)
                endpoint.rejected(*response, code)
                self.assertNotIn('job_id', response[1], 'Backend failure unexpectedly submitted a job')
