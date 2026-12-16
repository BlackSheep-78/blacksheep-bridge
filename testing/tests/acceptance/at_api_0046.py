"""AT-API-0046 — Job lifecycle."""
import run_legacy
import test_playbook
from run_legacy import *
from test_playbook import *

class Test(run_legacy.Acceptance):
    def test_AT_API_0046_job_lifecycle(self):
        selected = os.environ.get('BRIDGE_TEST_JOB_PROJECT', '')
        self.assertTrue(selected.startswith('acceptance-fixture-'), 'Set BRIDGE_TEST_JOB_PROJECT to a clean disposable pull fixture')
        project, _ = self.git_project('pull', selected)
        for invalid in (None, '', 'not-a-job', 'a' * 31, 'g' * 32, '../job', [], 42):
            self.rejected(*self.management('status', project=project, job_id=invalid), 422)
        self.rejected(*self.management('status', project=project, job_id=uuid.uuid4().hex), 422)
        seen = set()
        for _ in range(2):
            status, submission = self.management('pull', project=project)
            self.assertEqual(status, 200)
            self.assertIs(submission.get('ok'), True)
            job_id = submission.get('job_id', '')
            self.assertRegex(job_id, '^[0-9a-f]{32}$')
            self.assertNotIn(job_id, seen)
            seen.add(job_id)
            self.assertIn(submission.get('state'), ('queued', 'running'))
            rank = {'queued': 0, 'running': 1, 'succeeded': 2, 'failed': 2, 'interrupted': 2}
            previous = rank[submission['state']]
            deadline = time.monotonic() + 30
            terminal = None
            while time.monotonic() < deadline:
                status, result = self.management('status', project=project, job_id=job_id)
                self.assertEqual(status, 200)
                self.assertIs(result.get('ok'), True)
                job = result['job']
                self.assertEqual(job.get('job_id'), job_id)
                self.assertEqual(job.get('project'), project)
                self.assertEqual(job.get('action'), 'pull')
                self.assertIn(job.get('state'), rank)
                self.assertGreaterEqual(rank[job['state']], previous, 'Job state moved backwards')
                previous = rank[job['state']]
                if previous == 2:
                    terminal = job
                    break
                time.sleep(0.1)
            self.assertIsNotNone(terminal, 'Job did not reach a terminal state')
            self.assertEqual(terminal['state'], 'succeeded', 'Clean disposable pull must succeed')
            self.assertRegex(terminal.get('commit', ''), '^[0-9a-f]{40}$')
            status, repeated = self.management('status', project=project, job_id=job_id)
            self.assertEqual(status, 200)
            self.assertIs(repeated.get('ok'), True)
            for key in ('job_id', 'project', 'action', 'state', 'commit'):
                self.assertEqual(repeated['job'].get(key), terminal.get(key), 'Terminal job changed')
