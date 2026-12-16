"""VFY-0035 — Unknown host rejected."""
import run_legacy
import test_playbook
from run_legacy import *
from test_playbook import *

class Test(test_playbook.PlaybookTests):
    def test_unknown_host_rejected(self):
        self.book['hosts'] = ['missing']
        self.write()
        with self.assertRaises(ValueError):
            plan(self.path)
