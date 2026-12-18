"""AT-API-0033 — Write conflicts."""
import run_legacy
import test_playbook
from run_legacy import *
from test_playbook import *

class Test(run_legacy.Acceptance):
    def test_AT_API_0033_write_conflicts(self):
        root, files = self.fixture()
        path = root + '/text.txt'
        expected = files['text.txt']
        digest = hashlib.sha256(expected).hexdigest()
        for extra in ({}, {'expected_sha256': None}, {'expected_sha256': 'invalid'}, {'expected_sha256': '0' * 64}):
            with self.subTest(version=extra.get('expected_sha256', 'missing')):
                status, rejected = self.management('write', path=path, content='must not overwrite', **extra)
                expected_status = 422 if extra.get('expected_sha256') == '0' * 64 else 400
                self.rejected(status, rejected, expected_status)
                if expected_status == 400:
                    self.assertEqual(rejected.get('error'), 'Invalid tool arguments')
                status, result = self.management('read', path=path)
                self.assertEqual(status, 200)
                self.assertEqual(base64.b64decode(result['content'], validate=True), expected)
                self.assertEqual(result['sha256'], digest)
        status, _ = self.management('write', path=path, expected_sha256=digest, content='new version')
        self.assertEqual(status, 200)
        self.rejected(*self.management('write', path=path, expected_sha256=digest, content='stale writer'), 422)
        status, result = self.management('read', path=path)
        self.assertEqual(status, 200)
        self.assertEqual(base64.b64decode(result['content'], validate=True), b'new version')
