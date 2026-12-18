"""Storm DEV worktree syntax preflight regression tests."""
import unittest
from unittest.mock import patch
from test_deploy import Fixture, m


class WorktreePreflightTests(Fixture):
    def setUp(self):
        super().setUp()
        self.manager = self.managers['dev']
        self.manager.config['project'] = 'blacksheep-storm'
        self.repo = self.repos['dev']
        for name in ('install.sh', 'deploy/check-dev-https.py',
                     'tests/acceptance/test_https.py', 'tests/acceptance/test_bucket.py'):
            target = self.repo / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text('echo ok\n' if name.endswith('.sh') else 'pass\n')

    def test_dirty_worktree_syntax_preflight_does_not_issue_receipt(self):
        job = self.wait('dev', 'test', suite='worktree_syntax', commit=self.initial)
        self.assertEqual(job['state'], 'succeeded', job.get('error'))
        self.assertEqual(job['preflight'], 'passed')
        self.assertEqual(len(job['file_sha256']), 4)
        self.assertFalse(list(self.manager.state.glob('tested-*.json')))

    def test_invalid_python_fails_without_receipt(self):
        (self.repo / 'tests/acceptance/test_https.py').write_text('def broken(:\n')
        job = self.wait('dev', 'test', suite='worktree_syntax', commit=self.initial)
        self.assertEqual(job['state'], 'failed')
        self.assertFalse(list(self.manager.state.glob('tested-*.json')))

    def test_live_and_other_project_rejected(self):
        with self.assertRaises(ValueError):
            self.managers['live'].request({'action':'test','suite':'worktree_syntax','commit':self.initial})
        self.manager.config['project'] = 'blacksheep-bridge'
        with self.assertRaises(ValueError):
            self.manager.request({'action':'test','suite':'worktree_syntax','commit':self.initial})

    def test_symlink_source_rejected(self):
        target = self.repo / 'deploy/check-dev-https.py'
        target.unlink()
        target.symlink_to(self.repo / 'install.sh')
        job = self.wait('dev', 'test', suite='worktree_syntax', commit=self.initial)
        self.assertEqual(job['state'], 'failed')
        self.assertFalse(list(self.manager.state.glob('tested-*.json')))


if __name__ == '__main__':
    unittest.main()
