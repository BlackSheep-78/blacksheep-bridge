"""AT-API-0028 — File reads."""
import run_legacy
import test_playbook
from run_legacy import *
from test_playbook import *

class Test(run_legacy.Acceptance):
    def test_AT_API_0028_file_reads(self):
        root, files = self.fixture()
        for name, expected in files.items():
            with self.subTest(file=name):
                path = root + '/' + name
                status, result = self.management('read', path=path)
                self.assertEqual(status, 200)
                self.assertIs(result.get('ok'), True)
                self.assertEqual(result.get('path'), path)
                self.assertEqual(result.get('encoding'), 'base64')
                self.assertEqual(base64.b64decode(result['content'], validate=True), expected)
                self.assertEqual(result.get('size'), len(expected))
                self.assertEqual(result.get('sha256'), hashlib.sha256(expected).hexdigest())
