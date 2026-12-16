"""VFY-0034 — Unknown id rejected."""
import run_legacy
import test_playbook
from run_legacy import *
from test_playbook import *

class Test(test_playbook.PlaybookTests):
    def test_unknown_id_rejected(self):
        self.book['tests'] = ['AT-API-9999']
        self.write()
        with self.assertRaises(ValueError):
            plan(self.path)
