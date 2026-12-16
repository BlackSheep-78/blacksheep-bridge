"""VFY-0041 — Cycles and unknown group rejected."""
import run_legacy
import test_playbook
from run_legacy import *
from test_playbook import *

class Test(test_playbook.PlaybookTests):
    def test_cycles_and_unknown_group_rejected(self):
        for groups, selection in [({'a': ['@b'], 'b': ['@a']}, ['@a']), ({}, ['@missing'])]:
            with self.assertRaises(ValueError):
                expand(selection, {'AT-API-0001': ''}, groups)
        self.grouped()
        self.book['recipes']['dev'] = [{'group': 'mixed'}]
        self.write()
        with self.assertRaises(ValueError):
            plan(self.path, True)
