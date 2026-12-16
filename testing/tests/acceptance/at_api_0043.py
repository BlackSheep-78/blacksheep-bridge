"""AT-API-0043 — Git pull."""
import run_legacy
import test_playbook
from run_legacy import *
from test_playbook import *

class Test(run_legacy.Acceptance):
    def test_AT_API_0043_git_pull(self):
        fixtures = json.loads(os.environ.get('BRIDGE_TEST_PULL_PROJECTS', '{}'))
        self.assertEqual(set(fixtures), {'clean', 'dirty', 'diverged', 'fetch_failure'}, 'Set BRIDGE_TEST_PULL_PROJECTS to four disposable pull fixtures')
        for scenario, fixture in fixtures.items():
            with self.subTest(scenario=scenario):
                project, entry = self.git_project('pull', fixture.get('project'))
                checkout = fixture.get('checkout')
                self.assertTrue(isinstance(checkout, str) and Path(checkout).is_absolute(), 'Fixture checkout must be independently readable from the runner')
    
                def git(*args):
                    result = subprocess.run(['git', '--literal-pathspecs', '-c', 'core.fsmonitor=false', '-C', checkout, *args], capture_output=True, text=True, timeout=30, env={**os.environ, 'GIT_TERMINAL_PROMPT': '0'})
                    self.assertEqual(result.returncode, 0, 'Independent fixture observation failed')
                    return result.stdout.strip()
    
                def observe():
                    return (git('rev-parse', 'HEAD'), git('status', '--porcelain=v1'), git('diff', '--binary', 'HEAD'), git('hash-object', '--', 'canary.txt'))
                self.assertEqual(git('rev-parse', '--show-toplevel'), checkout)
                self.assertEqual(git('symbolic-ref', '--short', 'HEAD'), entry['branch'])
                before = observe()
                self.assertRegex(before[0], '^[0-9a-f]{40}$')
                if scenario == 'dirty':
                    self.assertTrue(before[1], 'Dirty fixture must contain local changes')
                else:
                    self.assertEqual(before[1], '', 'Fixture must start clean')
                target = fixture.get('expected_commit', '')
                if scenario == 'clean':
                    self.assertRegex(target, '^[0-9a-f]{40}$')
                    self.assertNotEqual(before[0], target, 'Clean fixture must require a real update')
                status, submission = self.management('pull', project=project)
                self.assertEqual(status, 200)
                job = self.wait_job(project, submission)
                self.assertEqual(job.get('action'), 'pull')
                after = observe()
                self.assertEqual(git('symbolic-ref', '--short', 'HEAD'), entry['branch'])
                if scenario == 'clean':
                    self.assertEqual(job.get('state'), 'succeeded')
                    self.assertEqual(job.get('previous_commit'), before[0])
                    self.assertEqual(job.get('commit'), target)
                    self.assertEqual(after[0], target)
                    self.assertEqual(after[1], '')
                else:
                    self.assertEqual(job.get('state'), 'failed')
                    self.assertIsInstance(job.get('error'), str)
                    self.assertTrue(job['error'])
                    self.assertEqual(after, before, 'Failed pull changed HEAD or fixture work')
