"""AT-API-0038 — Git diff."""
import run_legacy
import test_playbook
from run_legacy import *
from test_playbook import *

class Test(run_legacy.Acceptance):
    def test_AT_API_0038_git_diff(self):
        project, _ = self.git_project('diff')
        paths = ['unstaged.txt', 'untracked.txt']
        status, review = self.management('diff', project=project, paths=paths)
        self.assertEqual(status, 200)
        self.assertIs(review.get('ok'), True)
        self.assertEqual(review['paths'], sorted(paths))
        self.assertRegex(review.get('head', ''), '^[0-9a-f]{40}$')
        self.assertRegex(review.get('snapshot', ''), '^[0-9a-f]{64}$')
        self.assertIs(review.get('truncated'), False)
        self.assertIn('unstaged.txt', review['unstaged'])
        self.assertIn('untracked.txt', review['untracked'])
        self.assertNotIn('staged.txt', review['paths'])
        for path in paths:
            status, read = self.management('read', project=project, path=path)
            self.assertEqual(status, 200)
            content = base64.b64decode(read['content'], validate=True)
            self.assertEqual(review['file_versions'][path], hashlib.sha256(content).hexdigest())
            blob = b'blob ' + str(len(content)).encode() + b'\x00' + content
            self.assertEqual(review['file_blobs'][path], hashlib.sha1(blob).hexdigest())
        status, repeated = self.management('diff', project=project, paths=paths)
        self.assertEqual(status, 200)
        self.assertEqual(repeated['snapshot'], review['snapshot'])
        for selection in (None, [], ['.'], ['../outside'], ['/absolute'], ['.git/config']):
            with self.subTest(paths=selection):
                self.rejected(*self.management('diff', project=project, paths=selection), 422)
