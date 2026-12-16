"""VFY-0049 — Auto load and endpoint binding."""
import run_legacy
import test_playbook
from run_legacy import *
from test_playbook import *

class Test(test_playbook.CredentialSafetyTests):
    def test_auto_load_and_endpoint_binding(self):
        with mock.patch.dict(os.environ, {}, clear=True), mock.patch.object(run.Acceptance, 'instance_config', self.config), mock.patch.object(run.Acceptance, 'url', 'http://dev.local/'):
            case = run.Acceptance('test_AT_API_0001_discovery')
            self.assertEqual(case.authenticated_headers()['X-Bridge-Token'], self.secret)
            self.assertEqual(case.authenticated_headers(True)['X-Bridge-Deploy-Token'], self.secret)
            case.url = 'http://other.local/'
            with self.assertRaisesRegex(AssertionError, 'does not match'):
                case.authenticated_headers()
