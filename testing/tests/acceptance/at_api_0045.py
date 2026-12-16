"""AT-API-0045 — Install pinning."""
import run_legacy
import test_playbook
from run_legacy import *
from test_playbook import *

class Test(run_legacy.Acceptance):
    def test_AT_API_0045_install_pinning(self):
        fixtures = json.loads(os.environ.get('BRIDGE_TEST_INSTALL_PROJECTS', '{}'))
        self.assertEqual(set(fixtures), {'receipt', 'auto_test', 'installer_failure', 'stale_commit', 'no_installer', 'test_failure'}, 'Set BRIDGE_TEST_INSTALL_PROJECTS to six disposable installer fixtures')
        for scenario, fixture in fixtures.items():
            with self.subTest(scenario=scenario):
                project, _ = self.git_project('pull' if scenario == 'no_installer' else 'install', fixture.get('project'))
                commit = fixture.get('commit', '')
                self.assertRegex(commit, '^[0-9a-f]{40}$')
                if scenario == 'no_installer':
                    self.rejected(*self.management('install', project=project, commit=commit), 422)
                    continue
                for invalid in (None, '', commit[:12], 'z' * 40):
                    self.rejected(*self.management('install', project=project, commit=invalid), 422)
                receipt = None
                if scenario in ('receipt', 'auto_test'):
                    state_dir = fixture.get('state_dir', '')
                    self.assertTrue(state_dir and Path(state_dir).is_absolute())
                    receipt = Path(state_dir) / ('tested-' + project + '-' + commit + '.json')
                    if scenario == 'receipt':
                        previous = json.loads(receipt.read_text())
                        self.assertEqual(previous.get('commit'), commit)
                        self.assertIs(previous.get('passed'), True)
                    else:
                        self.assertFalse(receipt.exists(), 'Automatic-test fixture must start without a receipt')
                status, submission = self.management('install', project=project, commit=commit)
                self.assertEqual(status, 200)
                job = self.wait_job(project, submission)
                self.assertEqual(job.get('action'), 'install')
                self.assertEqual(job.get('requested_commit'), commit)
                if scenario in ('receipt', 'auto_test'):
                    self.assertEqual(job.get('state'), 'succeeded')
                    self.assertEqual(job.get('commit'), commit)
                    self.assertEqual(job.get('installer_exit_code'), 0)
                    recorded = json.loads(receipt.read_text())
                    self.assertEqual(recorded.get('commit'), commit)
                    self.assertIs(recorded.get('passed'), True)
                    if scenario == 'receipt':
                        self.assertEqual(recorded, previous, 'Existing valid test receipt was replaced')
                    else:
                        self.assertEqual(recorded.get('job_id'), job['job_id'])
                else:
                    self.assertEqual(job.get('state'), 'failed')
                    self.assertIsInstance(job.get('error'), str)
                    if scenario == 'installer_failure':
                        self.assertRegex(job['error'], 'Installer failed')
                        self.assertIsInstance(job.get('installer_exit_code'), int)
                        self.assertNotEqual(job['installer_exit_code'], 0)
                    elif scenario == 'stale_commit':
                        self.assertRegex(job['error'], 'commit changed')
                        self.assertNotIn('installer_exit_code', job)
                    else:
                        self.assertRegex(job['error'], 'Instance tests failed')
                        self.assertNotIn('installer_exit_code', job)
                    self.assertNotEqual(job.get('health_check'), 'passed')
