"""AT-API-0030 — Directory creation."""
import run_legacy
import test_playbook
from run_legacy import *
from test_playbook import *

class Test(run_legacy.Acceptance):
    def test_AT_API_0030_directory_creation(self):
        root, _ = self.fixture()
        path = root + '/new-directory'
        status, result = self.management('mkdir', path=path)
        self.assertEqual(status, 200)
        self.assertIs(result.get('created'), True)
        self.assertEqual(result.get('path'), path)
        status, listing = self.management('list', path=root)
        self.assertEqual(status, 200)
        self.assertIn({'path': path, 'type': 'directory', 'size': None}, listing['entries'])
        self.rejected(*self.management('mkdir', path=path), 422)
        self.rejected(*self.management('mkdir', path=root + '/missing-parent/child'), 422)
        self.rejected(*self.management('mkdir', path=root + '/text.txt/child'), 422)
