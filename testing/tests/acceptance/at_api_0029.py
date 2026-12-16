"""AT-API-0029 — Search."""
import run_legacy
import test_playbook
from run_legacy import *
from test_playbook import *

class Test(run_legacy.Acceptance):
    def test_AT_API_0029_search(self):
        root, _ = self.fixture()
        expected = {(root + '/text.txt', 1), (root + '/text.txt', 2), (root + '/nested/inside.txt', 1)}
        for i in range(105):
            path = root + '/page-{:03}.txt'.format(i)
            status, _ = self.management('write', path=path, create=True, content='acceptance-marker page')
            self.assertEqual(status, 200)
            expected.add((path, 1))
        matches, offset = ([], 0)
        while True:
            status, result = self.management('search', path=root, query='acceptance-marker', offset=offset)
            self.assertEqual(status, 200)
            for row in result['matches']:
                self.assertIn('acceptance-marker', row['text'])
                self.assertLessEqual(len(row['text']), 500)
                matches.append((row['path'], row['line']))
            nxt = result['next_offset']
            if nxt is None:
                self.assertIs(result['truncated'], False)
                break
            self.assertGreater(nxt, offset)
            self.assertLess(nxt, 200)
            offset = nxt
        self.assertEqual(set(matches), expected)
        self.assertEqual(len(matches), len(expected))
        for query in ('', 'x' * 201, None, ['invalid']):
            with self.subTest(query_type=type(query).__name__):
                self.rejected(*self.management('search', path=root, query=query), 422)
        cap_path = root + '/many-matches.txt'
        status, _ = self.management('write', path=cap_path, create=True, content='cap-marker\n' * 201)
        self.assertEqual(status, 200)
        status, result = self.management('search', path=root, query='cap-marker')
        self.assertEqual(status, 200)
        self.assertEqual(len(result['matches']), 200)
        self.assertIs(result['truncated'], True)
        self.assertIsInstance(result.get('resume_note'), str)
