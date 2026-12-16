"""VFY-0036 — Placeholder rejected."""
import run_legacy
import test_playbook
from run_legacy import *
from test_playbook import *

class Test(test_playbook.PlaybookTests):
    def test_placeholder_rejected(self):
        self.hosts['dev']['url'] = 'https://YOUR-DEV-HOST/'
        self.write()
        with self.assertRaises(ValueError):
            plan(self.path)
