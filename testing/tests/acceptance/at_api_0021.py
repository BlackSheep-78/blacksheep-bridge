"""AT-API-0021 — Request size limits."""
import run_legacy
import test_playbook
from run_legacy import *
from test_playbook import *

class Test(run_legacy.Acceptance):
    def test_AT_API_0021_request_size_limits(self):
    
        def sized(prefix, length):
            suffix = b'"}'
            return prefix + b'a' * (length - len(prefix) - len(suffix)) + suffix
        prefix = b'{"operation":"echo","message":"size check","padding":"'
        status, result = self.request(method='POST', headers=self.authenticated_headers(), body=sized(prefix, 8192))
        self.assertEqual(status, 200)
        self.assertEqual(result.get('message'), 'size check')
        self.rejected(*self.request(method='POST', headers=self.authenticated_headers(), body=sized(prefix, 8193)), 413)
        prefix = b'{"action":"acceptance_nonexistent","padding":"'
        for size, expected in ((786432, 400), (786433, 413)):
            with self.subTest(management_bytes=size):
                self.rejected(*self.request(method='POST', headers=self.authenticated_headers(True), body=sized(prefix, size)), expected)
