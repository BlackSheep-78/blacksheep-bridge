"""AT-API-0042 — Push failures."""
import run_legacy
import test_playbook
from run_legacy import *
from test_playbook import *

class Test(run_legacy.Acceptance):
    def test_AT_API_0042_push_failures(self):
        status, discovery = self.request()
        self.assertEqual(status, 200)
        actions = next((r['actions'] for r in discovery['requests'] if r.get('header') == 'X-Bridge-Deploy-Token'))
        if discovery['environment'] in ('live', 'production'):
            for action in ('diff', 'commit', 'push', 'test'):
                self.assertNotIn(action, actions)
                self.rejected(*self.management(action, paths=['acceptance-denial-probe'], expected_head='0' * 40, expected_snapshot='0' * 64, message='must be denied', commit='0' * 40), 400)
            return
        project, _ = self.git_project('push')
        status, review = self.management('diff', project=project, paths=['staged.txt', 'unstaged.txt', 'untracked.txt'])
        self.assertEqual(status, 200)
        wrong_head = ('0' if review['head'][0] != '0' else '1') * 40
        status, submitted = self.management('push', project=project, expected_head=wrong_head)
        self.assertEqual(status, 200)
        job = self.wait_job(project, submitted)
        self.assertEqual(job.get('state'), 'failed')
        self.assertIsInstance(job.get('error'), str)
        self.assertIn('HEAD changed', job['error'])
        scenarios = json.loads(os.environ.get('BRIDGE_TEST_PUSH_FAILURE_PROJECTS', '{}'))
        self.assertIsInstance(scenarios, dict)
        self.assertEqual(set(scenarios), {'non_fast_forward', 'authentication_failure'}, 'Set BRIDGE_TEST_PUSH_FAILURE_PROJECTS to two registered disposable failure fixtures')
        for scenario, fixture in scenarios.items():
            with self.subTest(scenario=scenario):
                self.assertIsInstance(fixture, dict)
                fixture_project, entry = self.git_project('push', fixture.get('project'))
                remote = fixture.get('remote', '')
                parsed = urllib.parse.urlsplit(remote)
                self.assertTrue(remote and (not remote.startswith('-')))
                self.assertFalse(parsed.password or (parsed.scheme == 'https' and parsed.username))
                self.assertIn(parsed.scheme, ('', 'file', 'ssh', 'https'))
    
                def observe():
                    result = subprocess.run(['git', 'ls-remote', '--heads', remote, 'refs/heads/' + entry['branch']], capture_output=True, text=True, timeout=30, env={**os.environ, 'GIT_TERMINAL_PROMPT': '0', 'GIT_ALLOW_PROTOCOL': 'file:ssh:https'})
                    self.assertEqual(result.returncode, 0, 'Fixture remote must allow independent read-only observation')
                    self.assertTrue(result.stdout.strip())
                    return result.stdout.strip()
                remote_before = observe()
                status, state = self.management('git_status', project=fixture_project)
                self.assertEqual(status, 200)
                head = state['head']
                status, submitted = self.management('push', project=fixture_project, expected_head=head)
                self.assertEqual(status, 200)
                job = self.wait_job(fixture_project, submitted)
                self.assertEqual(job.get('state'), 'failed')
                self.assertIsInstance(job.get('error'), str)
                self.assertTrue(job['error'])
                if scenario == 'non_fast_forward':
                    self.assertRegex(job['error'].lower(), 'non.fast.forward|fetch first|rejected')
                else:
                    self.assertRegex(job['error'].lower(), 'permission denied|authentication|could not read|access denied')
                status, after = self.management('git_status', project=fixture_project)
                self.assertEqual(status, 200)
                self.assertEqual(after['head'], head)
                self.assertEqual(observe(), remote_before, 'Rejected push changed the remote branch')
