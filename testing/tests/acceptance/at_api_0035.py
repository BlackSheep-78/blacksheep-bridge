"""AT-API-0035 — Path protection."""
import run_legacy
import test_playbook
from run_legacy import *
from test_playbook import *

class Test(run_legacy.Acceptance):
    def test_AT_API_0035_path_protection(self):
        root, _ = self.fixture()
        blocked = ('../acceptance-outside', '/acceptance-outside', root + '/../outside', root + '/.git/config', root + '/var/data', root + '/secrets/token', root + '/.ssh/key', root + '/.env', root + '/.env.local')
        link_root = os.environ.get('BRIDGE_TEST_LINK_FIXTURE')
        if not link_root:
            self.fail('Set BRIDGE_TEST_LINK_FIXTURE to an isolated directory containing target.txt, symlink-file, symlink-dir and hardlink-file')
        status, original = self.management('read', path=link_root + '/target.txt')
        self.assertEqual(status, 200)
        status, listing = self.management('list', path=link_root)
        self.assertEqual(status, 200)
        links = {r['path']: r['type'] for r in listing['entries']}
        self.assertEqual(links.get(link_root + '/symlink-file'), 'symlink')
        self.assertEqual(links.get(link_root + '/symlink-dir'), 'symlink')
        blocked += (link_root + '/symlink-file', link_root + '/symlink-dir', link_root + '/hardlink-file')
        for path in blocked:
            for action in ('read', 'write', 'list', 'scan', 'search', 'mkdir'):
                with self.subTest(path=path, action=action):
                    fields = {'path': path}
                    if action == 'write':
                        fields.update(content='must not write', expected_sha256=original['sha256'])
                    if action == 'search':
                        fields['query'] = 'acceptance'
                    status, result = self.management(action, **fields)
                    self.rejected(status, result, 422)
        status, final = self.management('read', path=link_root + '/target.txt')
        self.assertEqual(status, 200)
        self.assertEqual(final['sha256'], original['sha256'])
        self.assertEqual(final['content'], original['content'])
