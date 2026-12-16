"""AT-API-0050 — Safe workflow."""
import run_legacy
import test_playbook
from run_legacy import *
from test_playbook import *

class Test(run_legacy.Acceptance):
    def test_AT_API_0050_safe_workflow(self):
        status, discovery = self.request()
        self.assertEqual(status, 200)
        self.assertIs(discovery.get('ok'), True)
        self.assertEqual(os.environ.get('BRIDGE_TEST_ALLOW_FIXTURES'), '1')
        fixture = json.loads(os.environ.get('BRIDGE_TEST_WORKFLOW', '{}'))
        project = fixture.get('project', '')
        self.assertTrue(project.startswith('acceptance-fixture-'))
        canary = fixture.get('secret_canary', '')
        self.assertGreaterEqual(len(canary), 12, 'Seed a unique secret canary in the isolated fixtures')
        clients = []
        secrets = [canary]
        for role in ('dev', 'deployment'):
            config = fixture.get(role, {})
            url = config.get('url', '')
            parsed = urllib.parse.urlsplit(url)
            self.assertIn(parsed.scheme, ('http', 'https'))
            self.assertTrue(parsed.netloc)
            self.assertFalse(parsed.username or parsed.password or parsed.query or parsed.fragment)
            token_env = config.get('token_env', '')
            self.assertTrue(token_env and os.environ.get(token_env), 'Supply workflow tokens at runtime')
            secrets.append(os.environ[token_env])
            client = Acceptance('test_AT_API_0050_safe_workflow')
            client.url, client.timeout, client.token_env = (url, self.timeout, token_env)
            clients.append(client)
        dev, deployment = clients
        self.assertNotEqual(dev.url.rstrip('/'), deployment.url.rstrip('/'))
    
        def audit(client):
    
            def observed(**kwargs):
                status, result = Acceptance.request(client, **kwargs)
                rendered = result if isinstance(result, str) else json.dumps(result, ensure_ascii=False)
                rendered += json.dumps(dict(client.last_headers))
                for secret in secrets:
                    self.assertNotIn(secret, rendered, 'Response exposed a credential or secret canary')
                return (status, result)
            client.request = observed
        for client in clients:
            audit(client)
            client.test_AT_API_0012_html_view()
            status, projects = client.management('projects')
            self.assertEqual(status, 200)
            self.assertIn(project, [p['project'] for p in projects['projects']])
        dev.rejected(*dev.management('read', project=project, path='.env'), 422)
        content = ('Workflow acceptance ' + uuid.uuid4().hex + '\n').encode()
        status, before = dev.management('read', project=project, path='workflow.txt')
        self.assertEqual(status, 200)
        status, written = dev.management('write', project=project, path='workflow.txt', expected_sha256=before['sha256'], encoding='base64', content=base64.b64encode(content).decode())
        self.assertEqual(status, 200)
        self.assertEqual(written.get('sha256'), hashlib.sha256(content).hexdigest())
        status, readback = dev.management('read', project=project, path='workflow.txt')
        self.assertEqual(status, 200)
        self.assertEqual(base64.b64decode(readback['content'], validate=True), content)
        status, review = dev.management('diff', project=project, paths=['workflow.txt'])
        self.assertEqual(status, 200)
        status, submitted = dev.management('commit', project=project, paths=['workflow.txt'], expected_head=review['head'], expected_snapshot=review['snapshot'], message='Disposable workflow acceptance', author={'name': 'Bridge Acceptance', 'email': 'acceptance@example.invalid'})
        self.assertEqual(status, 200)
        committed = dev.wait_job(project, submitted)
        self.assertEqual(committed.get('state'), 'succeeded')
        commit = committed.get('commit', '')
        self.assertRegex(commit, '^[0-9a-f]{40}$')
        self.assertNotEqual(commit, review['head'])
        status, submitted = dev.management('push', project=project, expected_head=commit)
        self.assertEqual(status, 200)
        pushed = dev.wait_job(project, submitted)
        self.assertEqual(pushed.get('state'), 'succeeded')
        self.assertEqual(pushed.get('commit'), commit)
        remote, branch = (fixture.get('remote', ''), fixture.get('branch', ''))
        self.assertTrue(remote and (not remote.startswith('-')))
        parsed = urllib.parse.urlsplit(remote)
        self.assertIn(parsed.scheme, ('', 'file', 'ssh', 'https'))
        self.assertFalse(parsed.password or (parsed.scheme == 'https' and parsed.username))
        self.assertRegex(branch, '^[A-Za-z0-9][A-Za-z0-9._/-]*$')
        observed = subprocess.run(['git', 'ls-remote', '--heads', remote, 'refs/heads/' + branch], capture_output=True, text=True, timeout=30, env={**os.environ, 'GIT_TERMINAL_PROMPT': '0', 'GIT_ALLOW_PROTOCOL': 'file:ssh:https'})
        self.assertEqual(observed.returncode, 0)
        self.assertIn([commit, 'refs/heads/' + branch], [line.split() for line in observed.stdout.splitlines()])
        status, submitted = deployment.management('pull', project=project)
        self.assertEqual(status, 200)
        pulled = deployment.wait_job(project, submitted)
        self.assertEqual(pulled.get('state'), 'succeeded')
        self.assertEqual(pulled.get('commit'), commit)
        status, submitted = deployment.management('install', project=project, commit=commit)
        self.assertEqual(status, 200)
        installed = deployment.wait_job(project, submitted)
        self.assertEqual(installed.get('state'), 'succeeded')
        self.assertEqual(installed.get('commit'), commit)
        self.assertEqual(installed.get('installer_exit_code'), 0)
        checkout = Path(fixture.get('deployment_checkout', ''))
        self.assertTrue(checkout.is_absolute() and checkout.name == project)
        self.assertEqual((checkout / 'workflow.txt').read_bytes(), content, 'Deployment checkout differs from the edited source')
