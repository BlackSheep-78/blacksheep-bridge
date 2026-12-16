"""AT-API-0047 — Isolation."""
import run_legacy
import test_playbook
from run_legacy import *
from test_playbook import *

class Test(run_legacy.Acceptance):
    def test_AT_API_0047_isolation(self):
        fixture = json.loads(os.environ.get('BRIDGE_TEST_ISOLATION', '{}'))
        project, other = (fixture.get('project', ''), fixture.get('other_project', ''))
        self.assertNotEqual(project, other)
        self.assertTrue(all((p.startswith('acceptance-fixture-') for p in (project, other))))
        self.assertEqual(os.environ.get('BRIDGE_TEST_ALLOW_FIXTURES'), '1')
        peer_config = fixture.get('peer', {})
        peer_url = peer_config.get('url', '')
        parsed = urllib.parse.urlsplit(peer_url)
        self.assertIn(parsed.scheme, ('http', 'https'))
        self.assertTrue(parsed.netloc)
        self.assertFalse(parsed.username or parsed.password or parsed.query or parsed.fragment)
        self.assertNotEqual(peer_url.rstrip('/'), self.url.rstrip('/'))
        peer = Acceptance('test_AT_API_0047_isolation')
        peer.url, peer.timeout = (peer_url, self.timeout)
        peer.token_env = peer_config.get('token_env', 'BRIDGE_TEST_PEER_TOKEN')
        endpoints = [(self, fixture), (peer, peer_config)]
        jobs = []
        for endpoint, config in endpoints:
            status, discovery = endpoint.request()
            self.assertEqual(status, 200)
            self.assertEqual(discovery.get('environment'), config.get('environment'))
            status, registered = endpoint.management('projects')
            self.assertEqual(status, 200)
            entries = {p['project']: p for p in registered['projects']}
            for name in (project, other):
                self.assertIn(name, entries)
                self.assertIn('pull', entries[name]['actions'])
                status, submission = endpoint.management('pull', project=name)
                self.assertEqual(status, 200)
                job = endpoint.wait_job(name, submission)
                self.assertEqual(job.get('state'), 'succeeded')
                jobs.append((endpoint, name, job['job_id']))
                wrong = other if name == project else project
                endpoint.rejected(*endpoint.management('status', project=wrong, job_id=job['job_id']), 422)
                if 'read' in entries[name]['actions']:
                    status, result = endpoint.management('read', project=name, path='isolation-marker.txt')
                    self.assertEqual(status, 200)
                    self.assertEqual(base64.b64decode(result['content'], validate=True).decode('utf-8'), config['markers'][name])
                else:
                    endpoint.rejected(*endpoint.management('read', project=name, path='isolation-marker.txt'), 400)
            endpoint.rejected(*endpoint.management('status', project=project, environment='acceptance-wrong-environment', job_id=job['job_id']), 422)
        self.assertEqual(len({job_id for _, _, job_id in jobs}), 4)
        for origin, name, job_id in jobs:
            target = peer if origin is self else self
            target.rejected(*target.management('status', project=name, job_id=job_id), 422)
            status, result = origin.management('status', project=name, job_id=job_id)
            self.assertEqual(status, 200)
            self.assertEqual(result['job']['project'], name)
            self.assertEqual(result['job']['state'], 'succeeded')
