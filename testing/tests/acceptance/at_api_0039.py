"""AT-API-0039 — Scoped commit."""
import run_legacy
import test_playbook
from run_legacy import *
from test_playbook import *

class Test(run_legacy.Acceptance):
    def test_AT_API_0039_scoped_commit(self):
        project, _ = self.git_project('commit')
        paths = ['staged.txt', 'unstaged.txt', 'untracked.txt']
        status, review = self.management('diff', project=project, paths=paths)
        self.assertEqual(status, 200)
        status, submission = self.management('commit', project=project, paths=paths, expected_head=review['head'], expected_snapshot=review['snapshot'], message='Acceptance fixture scoped commit', author={'name': 'Bridge Acceptance', 'email': 'acceptance@example.invalid'})
        self.assertEqual(status, 200)
        job = self.wait_job(project, submission)
        self.assertEqual(job.get('state'), 'succeeded')
        self.assertEqual(job.get('action'), 'commit')
        self.assertRegex(job.get('commit', ''), '^[0-9a-f]{40}$')
        self.assertNotEqual(job['commit'], review['head'])
        self.assertEqual(job['parameters']['paths'], paths)
        self.assertEqual(job['parameters']['author'], {'name': 'Bridge Acceptance', 'email': 'acceptance@example.invalid'})
        status, after = self.management('diff', project=project, paths=paths)
        self.assertEqual(status, 200)
        self.assertEqual(after['head'], job['commit'])
        self.assertEqual(after['status'], '')
        self.assertEqual(after['staged'], '')
        self.assertEqual(after['unstaged'], '')
        self.assertEqual(after['untracked'], [])
        self.assertEqual(after['file_versions'], review['file_versions'])
