"""AT-API-0025 — Management validation."""
import run_legacy
import test_playbook
from run_legacy import *
from test_playbook import *

class Test(run_legacy.Acceptance):
    def test_AT_API_0025_management_validation(self):
        headers = self.authenticated_headers(True)
        for body in (b'{invalid', b'null', b'[]', {}, {'action': 'acceptance_unknown'}):
            with self.subTest(body_type=type(body).__name__):
                status, result = self.request(method='POST', headers=headers, body=body)
                self.rejected(status, result, 400)
                self.assertNotIn('job_id', result)
        # The manifest rejects a mismatched environment before dispatch (HTTP 400).
        status, result = self.request(method='POST', headers=headers, body={'action': 'projects', 'environment': 'acceptance-wrong-environment'})
        self.rejected(status, result, 400)
        self.assertEqual(result.get('error'), 'Environment mismatch')
        self.assertNotIn('job_id', result)
        rejected = ( {'action': 'status', 'project': 'acceptance-unregistered', 'job_id': '0' * 32}, {'action': 'status', 'job_id': 'not-a-job-id'}, {'action': 'status', 'job_id': None})
        for body in rejected:
            with self.subTest(action=body['action']):
                status, result = self.request(method='POST', headers=headers, body=body)
                self.rejected(status, result, 422)
                self.assertNotIn('job_id', result)
