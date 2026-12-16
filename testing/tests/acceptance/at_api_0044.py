"""AT-API-0044 — Standalone test."""
import run_legacy
import test_playbook
from run_legacy import *
from test_playbook import *

class Test(run_legacy.Acceptance):
    def test_AT_API_0044_standalone_test(self):
        status, discovery = self.request()
        self.assertEqual(status, 200)
        if discovery['environment'] in ('live', 'production'):
            self.rejected(*self.management('test', commit='0' * 40), 400)
            return
        fixtures = json.loads(os.environ.get('BRIDGE_TEST_TEST_PROJECTS', '{}'))
        self.assertEqual(set(fixtures), {'passing', 'failing', 'unsupported'}, 'Set BRIDGE_TEST_TEST_PROJECTS to three disposable test projects')
        for scenario, fixture in fixtures.items():
            with self.subTest(scenario=scenario):
                project, _ = self.git_project('test' if scenario != 'unsupported' else 'pull', fixture.get('project'))
                commit = fixture.get('commit', '')
                self.assertRegex(commit, '^[0-9a-f]{40}$')
                if scenario == 'unsupported':
                    self.rejected(*self.management('test', project=project, commit=commit), 422)
                    continue
                state_dir = fixture.get('state_dir', '')
                self.assertTrue(state_dir and Path(state_dir).is_absolute())
                receipt = Path(state_dir) / ('tested-' + project + '-' + commit + '.json')
                self.assertFalse(receipt.exists(), 'Reseed fixture: receipt must not predate this test')
                status, submission = self.management('test', project=project, commit=commit)
                self.assertEqual(status, 200)
                job = self.wait_job(project, submission)
                self.assertEqual(job.get('action'), 'test')
                self.assertEqual(job.get('requested_commit'), commit)
                if scenario == 'passing':
                    self.assertEqual(job.get('state'), 'succeeded')
                    self.assertEqual(job.get('commit'), commit)
                    self.assertEqual(job.get('tests'), 'passed')
                    recorded = json.loads(receipt.read_text())
                    self.assertEqual(recorded.get('commit'), commit)
                    self.assertIs(recorded.get('passed'), True)
                    self.assertEqual(recorded.get('job_id'), job['job_id'])
                else:
                    self.assertEqual(job.get('state'), 'failed')
                    self.assertRegex(job.get('error', ''), 'Instance tests failed')
                    self.assertNotEqual(job.get('tests'), 'passed')
                    self.assertFalse(receipt.exists(), 'Failed tests produced a receipt')
