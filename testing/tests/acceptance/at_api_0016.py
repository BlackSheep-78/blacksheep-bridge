"""AT-API-0016 — Http methods."""
import run_legacy
import test_playbook
from run_legacy import *
from test_playbook import *

class Test(run_legacy.Acceptance):
    def test_AT_API_0016_http_methods(self):
        for method in ('DELETE', 'PATCH', 'OPTIONS'):
            with self.subTest(method=method):
                self.rejected(*self.request(method=method), 405)
                self.assertEqual({v.strip() for v in self.last_headers.get('Allow', '').split(',')}, {'GET', 'POST'})
        status, _ = self.request(method='HEAD')
        self.assertEqual(status, 405)
        self.assertEqual({v.strip() for v in self.last_headers.get('Allow', '').split(',')}, {'GET', 'POST'})
