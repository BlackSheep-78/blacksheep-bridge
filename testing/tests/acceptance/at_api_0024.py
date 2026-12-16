"""AT-API-0024 — Project discovery."""
import run_legacy
import test_playbook
from run_legacy import *
from test_playbook import *

class Test(run_legacy.Acceptance):
    def test_AT_API_0024_project_discovery(self):
        status, discovery = self.request()
        self.assertEqual(status, 200)
        management = next((r for r in discovery['requests'] if r.get('header') == 'X-Bridge-Deploy-Token'))
        status, result = self.request(method='POST', headers=self.authenticated_headers(True), body={'action': 'projects'})
        self.assertEqual(status, 200)
        self.assertIs(result.get('ok'), True)
        self.assertEqual(result.get('environment'), discovery['environment'])
        self.assertEqual(result.get('default_project'), 'blacksheep-bridge')
        projects = result['projects']
        self.assertIsInstance(projects, list)
        names = [p['project'] for p in projects]
        self.assertIn('blacksheep-bridge', names)
        self.assertNotIn('secrets', names)
        self.assertEqual(len(names), len(set(names)))
        for project in projects:
            self.assertRegex(project['project'], '^[a-z0-9][a-z0-9_-]*$')
            self.assertIsInstance(project.get('branch'), str)
            self.assertTrue(project['branch'])
            self.assertEqual(project.get('environments'), [discovery['environment']])
            self.assertIsInstance(project.get('actions'), list)
            self.assertTrue(set(project['actions']) <= set(management['actions']))
