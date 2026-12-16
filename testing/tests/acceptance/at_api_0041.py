"""AT-API-0041 — Git push."""
import run_legacy
import test_playbook
from run_legacy import *
from test_playbook import *

class Test(run_legacy.Acceptance):
    def test_AT_API_0041_git_push(self):
        project, entry = self.git_project('push')
        remote = os.environ.get('BRIDGE_TEST_GIT_REMOTE')
        if not remote or remote.startswith('-'):
            self.fail('Set BRIDGE_TEST_GIT_REMOTE to the disposable fixture remote, visible from the runner')
        parsed = urllib.parse.urlsplit(remote)
        if parsed.password or (parsed.scheme == 'https' and parsed.username) or (parsed.scheme and parsed.scheme not in ('file', 'ssh', 'https')):
            self.fail('Use a credential-free file/SSH/HTTPS fixture remote')
        status, review = self.management('diff', project=project, paths=['staged.txt', 'unstaged.txt', 'untracked.txt'])
        self.assertEqual(status, 200)
        head = review['head']
        self.assertRegex(head, '^[0-9a-f]{40}$')
        status, submission = self.management('push', project=project, expected_head=head)
        self.assertEqual(status, 200)
        job = self.wait_job(project, submission)
        self.assertEqual(job.get('action'), 'push')
        self.assertEqual(job.get('state'), 'succeeded')
        self.assertEqual(job.get('commit'), head)
        branch = entry['branch']
        self.assertRegex(branch, '^[A-Za-z0-9][A-Za-z0-9._/-]*$')
        env = {**os.environ, 'GIT_TERMINAL_PROMPT': '0', 'GIT_ALLOW_PROTOCOL': 'file:ssh:https'}
        try:
            observed = subprocess.run(['git', 'ls-remote', '--heads', remote, 'refs/heads/' + branch], capture_output=True, text=True, timeout=30, env=env)
        except (OSError, subprocess.TimeoutExpired):
            self.fail('Unable to inspect disposable remote with git ls-remote')
        self.assertEqual(observed.returncode, 0, 'Disposable remote verification failed')
        tips = [line.split() for line in observed.stdout.splitlines()]
        self.assertIn([head, 'refs/heads/' + branch], tips, 'Remote branch does not match the pushed commit')
