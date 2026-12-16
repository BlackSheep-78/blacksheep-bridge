"""AT-API-0031 — File creation."""
import run_legacy
import test_playbook
from run_legacy import *
from test_playbook import *

class Test(run_legacy.Acceptance):
    def test_AT_API_0031_file_creation(self):
        root, _ = self.fixture()
        for name, encoding, content, expected in (('created-text.txt', 'utf-8', 'ação café', 'ação café'.encode('utf-8')), ('created-binary.bin', 'base64', 'AP8Q', b'\x00\xff\x10'), ('created-empty.txt', 'utf-8', '', b'')):
            with self.subTest(file=name):
                path = root + '/' + name
                status, result = self.management('write', path=path, create=True, encoding=encoding, content=content)
                self.assertEqual(status, 200)
                self.assertIs(result.get('created'), True)
                self.assertEqual(result.get('sha256'), hashlib.sha256(expected).hexdigest())
                self.rejected(*self.management('write', path=path, create=True, content='must not overwrite'), 422)
                status, result = self.management('read', path=path)
                self.assertEqual(status, 200)
                self.assertEqual(base64.b64decode(result['content'], validate=True), expected)
