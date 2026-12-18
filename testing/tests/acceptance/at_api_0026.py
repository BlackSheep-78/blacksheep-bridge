"""AT-API-0026 — Folder listing."""
import run_legacy
import test_playbook
from run_legacy import *
from test_playbook import *

class Test(run_legacy.Acceptance):
    def test_AT_API_0026_folder_listing(self):
        root, _ = self.fixture()
        expected = {root + '/' + name for name in ('binary.bin', 'empty.txt', 'nested', 'text.txt')}
        found, offset = ([], 0)
        while True:
            status, result = self.management('list', path=root, offset=offset, limit=2)
            self.assertEqual(status, 200)
            self.assertIs(result.get('ok'), True)
            found.extend((entry['path'] for entry in result['entries']))
            nxt = result['next_offset']
            if nxt is None:
                self.assertIs(result['truncated'], False)
                break
            self.assertGreater(nxt, offset)
            self.assertLessEqual(nxt, len(expected))
            offset = nxt
        self.assertEqual(set(found), expected)
        self.assertEqual(len(found), len(set(found)))
        for offset, limit in ((-1, 2), (0, 0), (0, 501), (True, 2)):
            with self.subTest(offset=offset, limit=limit):
                status, result = self.management('list', path=root, offset=offset, limit=limit)
                self.rejected(status, result, 400)
                self.assertEqual(result.get('error'), 'Invalid tool arguments')
