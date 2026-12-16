"""AT-API-0032 — Versioned update."""
import run_legacy
import test_playbook
from run_legacy import *
from test_playbook import *

class Test(run_legacy.Acceptance):
    def test_AT_API_0032_versioned_update(self):
        root, _ = self.fixture()
        path = root + '/text.txt'
        status, original = self.management('read', path=path)
        self.assertEqual(status, 200)
        content = 'Updated atomically — ação\n'
        digest = hashlib.sha256(content.encode('utf-8')).hexdigest()
        status, result = self.management('write', path=path, expected_sha256=original['sha256'], content=content)
        self.assertEqual(status, 200)
        self.assertIs(result.get('created'), False)
        self.assertEqual(result.get('sha256'), digest)
        self.assertEqual(result.get('size'), len(content.encode('utf-8')))
        status, updated = self.management('read', path=path)
        self.assertEqual(status, 200)
        self.assertEqual(base64.b64decode(updated['content'], validate=True), content.encode('utf-8'))
        self.assertEqual(updated['sha256'], digest)
        status, listing = self.management('list', path=root)
        self.assertEqual(status, 200)
        self.assertFalse(any(('/.bridge-write-' in r['path'] for r in listing['entries'])))
