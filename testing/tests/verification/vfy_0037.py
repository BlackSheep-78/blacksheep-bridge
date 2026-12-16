"""VFY-0037 — Bad options rejected."""
import run_legacy
import test_playbook
from run_legacy import *
from test_playbook import *

class Test(test_playbook.PlaybookTests):
    def test_bad_options_rejected(self):
        for field, value in [('keep_details', 0), ('timeout_seconds', -1), ('timeout_seconds', float('nan'))]:
            with self.subTest(field=field, value=value):
                original = self.book[field]
                self.book[field] = value
                self.write()
                with self.assertRaises(ValueError):
                    plan(self.path)
                self.book[field] = original
