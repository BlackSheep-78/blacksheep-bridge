"""AT-API-0027 — Recursive scan."""
import run_legacy
import test_playbook
from run_legacy import *
from test_playbook import *

class Test(run_legacy.Acceptance):
    def test_AT_API_0027_recursive_scan(self):
        """Scan existing repository folders without creating test data."""
        project = 'blacksheep-bridge'
    
        def pages(action, path):
            found, offset, seen_offsets = ([], 0, set())
            while True:
                self.assertNotIn(offset, seen_offsets, 'Pagination repeated an offset')
                seen_offsets.add(offset)
                status, result = self.management(action, project=project, path=path, offset=offset, limit=200)
                self.assertEqual(status, 200)
                self.assertIs(result.get('ok'), True)
                entries = result.get('entries')
                self.assertIsInstance(entries, list)
                self.assertLessEqual(len(entries), 200)
                for entry in entries:
                    value = entry.get('path')
                    self.assertIsInstance(value, str)
                    self.assertFalse(value.startswith('/') or '..' in value.split('/'))
                    if path:
                        self.assertTrue(value.startswith(path + '/'), 'Scan returned a path outside the selected folder')
                    self.assertIn(entry.get('type'), ('file', 'directory', 'symlink'))
                found.extend(entries)
                nxt = result.get('next_offset')
                if nxt is None:
                    self.assertIs(result.get('truncated'), False, 'Scan ended without a continuation for truncated data')
                    break
                self.assertIs(type(nxt), int)
                self.assertGreater(nxt, offset)
                offset = nxt
            paths = [entry['path'] for entry in found]
            self.assertEqual(len(paths), len(set(paths)), 'Duplicate paths across pages')
            return found
        folders = [entry['path'] for entry in pages('list', '') if entry['type'] == 'directory']
        if not folders:
            self.skipTest('No existing repository folders to scan')
        for folder in folders:
            with self.subTest(folder=folder):
                direct = pages('list', folder)
                scanned = pages('scan', folder)
                self.assertTrue({entry['path'] for entry in direct} <= {entry['path'] for entry in scanned}, 'Recursive scan omitted directly listed entries')
