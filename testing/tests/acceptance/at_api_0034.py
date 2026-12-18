"""AT-API-0034 — File limits."""
import run_legacy
import test_playbook
from run_legacy import *
from test_playbook import *

class Test(run_legacy.Acceptance):
    def test_AT_API_0034_file_limits(self):
        root, _ = self.fixture()
        content = bytes(range(256)) * 2048
        path = root + '/boundary.bin'
        status, result = self.management('write', path=path, create=True, encoding='base64', content=base64.b64encode(content).decode('ascii'))
        self.assertEqual(status, 200)
        self.assertEqual(result.get('size'), 524288)
        status, result = self.management('read', path=path)
        self.assertEqual(status, 200)
        self.assertEqual(result['size'], 524288)
        self.assertEqual(result['sha256'], hashlib.sha256(content).hexdigest())
        self.assertEqual(hashlib.sha256(base64.b64decode(result['content'], validate=True)).hexdigest(), result['sha256'])
        invalid = (('base64', base64.b64encode(content + b'x').decode('ascii')), ('utf-8', 'é' * 262145), ('base64', '%%%notbase64'), ('unknown', 'text'), ('utf-8', None))
        for i, (encoding, value) in enumerate(invalid):
            target = root + '/invalid-{}'.format(i)
            with self.subTest(example=i):
                status, rejected = self.management('write', path=target, create=True, encoding=encoding, content=value)
                expected_status = 400 if i in (3, 4) else 422
                self.rejected(status, rejected, expected_status)
                if expected_status == 400:
                    self.assertEqual(rejected.get('error'), 'Invalid tool arguments')
                self.rejected(*self.management('read', path=target), 422)
        self.rejected(*self.management('write', path=path, expected_sha256=result['sha256'], encoding='base64', content=base64.b64encode(content + b'x').decode('ascii')), 422)
        status, final = self.management('read', path=path)
        self.assertEqual(status, 200)
        self.assertEqual(final['sha256'], hashlib.sha256(content).hexdigest())
