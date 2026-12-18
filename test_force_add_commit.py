"""Regression tests for guarded force-stage of explicitly reviewed ignored files."""
import unittest
from test_deploy import Fixture


class ForceAddTests(Fixture):
    def test_ignored_regular_file_can_commit(self):
        repo = self.repos['dev']
        (repo / '.gitignore').write_text('lib/\n')
        (repo / 'lib').mkdir()
        (repo / 'lib' / 'approved.php').write_text('<?php echo 1;\n')
        review = self.managers['dev'].snapshot(['lib/approved.php'])
        job = self.wait('dev', 'commit', paths=['lib/approved.php'],
                        expected_head=self.initial, expected_snapshot=review['snapshot'],
                        message='Add reviewed ignored file',
                        author={'name':'Test', 'email':'test@example.invalid'})
        self.assertEqual(job['state'], 'succeeded', job.get('error'))
        self.assertIn('lib/approved.php', self.cmd('git','-C',str(repo),'ls-files'))

    def test_directory_cannot_be_force_staged(self):
        repo = self.repos['dev']
        (repo / 'folder').mkdir()
        (repo / 'folder' / 'file.txt').write_text('safe\n')
        with self.assertRaisesRegex(ValueError, 'regular source files'):
            self.managers['dev'].snapshot(['folder'])


if __name__ == '__main__':
    unittest.main()
