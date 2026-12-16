"""VFY-0050 — Explicit environment wins."""
import run_legacy
import test_playbook
from run_legacy import *
from test_playbook import *

class Test(test_playbook.CredentialSafetyTests):
    def test_explicit_environment_wins(self):
        with mock.patch.dict(os.environ, {'BRIDGE_TEST_TOKEN': 'explicit-secret'}), mock.patch.object(run.Acceptance, 'instance_config', self.config):
            self.assertEqual(run.Acceptance().authenticated_headers()['X-Bridge-Token'], 'explicit-secret')
