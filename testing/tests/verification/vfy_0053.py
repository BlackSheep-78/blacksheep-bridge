"""VFY-0053 — Prefix removal preserves nonmatching strings."""
import run_legacy
import test_playbook
from run_legacy import *
from test_playbook import *

class Test(test_playbook.Python38CompatibilityTests):
    def test_prefix_removal_preserves_nonmatching_strings(self):
        self.assertEqual(remove_prefix('/failure/timeout', '/failure/'), 'timeout')
        self.assertEqual(remove_prefix('/other/failure/', '/failure/'), '/other/failure/')
        self.assertEqual(remove_prefix('repeat-repeat-value', 'repeat-'), 'repeat-value')
        self.assertEqual(remove_prefix('abc', ''), 'abc')
