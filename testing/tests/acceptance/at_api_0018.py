"""AT-API-0018 — Invalid management token."""
import run_legacy
import test_playbook
from run_legacy import *
from test_playbook import *

class Test(run_legacy.Acceptance):
    def test_AT_API_0018_invalid_management_token(self):
        status, discovery = self.request()
        self.assertEqual(status, 200)
        transport = discovery['transport']
        blocked_http = urllib.parse.urlsplit(self.url).scheme == 'http' and transport['https_required_for_deployment'] is True
        status, result = self.request(method='POST', headers={'X-Bridge-Deploy-Token': 'acceptance-invalid-' + uuid.uuid4().hex}, body={'action': 'projects'})
        self.rejected(status, result, 403 if blocked_http else 401)
        steps = [r['step'] for r in result.get('trace', [])]
        self.assertNotIn('deployment_token_validated', steps)
        self.assertNotIn('deployment_socket_connected', steps)
        self.assertNotIn('job_id', result)
