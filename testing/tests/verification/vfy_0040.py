"""VFY-0040 — Recipe overlap deduplicated."""
import run_legacy
import test_playbook
from run_legacy import *
from test_playbook import *

class Test(test_playbook.PlaybookTests):
    def test_recipe_overlap_deduplicated(self):
        self.grouped()
        self.book['recipes']['mixed'].append({'group': 'dev'})
        self.write()
        _, targets, _, _, _, _ = plan(self.path, True)
        self.assertEqual([len(h['_test_names']) for _, h in targets], [2, 1])
