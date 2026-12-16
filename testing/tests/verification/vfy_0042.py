"""VFY-0042 — All future hosts and dry run."""
import run_legacy
import test_playbook
from run_legacy import *
from test_playbook import *

class Test(test_playbook.PlaybookTests):
    def test_all_future_hosts_and_dry_run(self):
        self.grouped()
        self.hosts['extra'] = {'environment': 'staging', 'url': self.url}
        self.write()
        _, targets, _, _, _, _ = plan(self.path, True, 'all')
        self.assertEqual(len(targets), 3)
        self.assertTrue(all((len(h['_test_names']) == case_count() for _, h in targets)))
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(execute(self.path, self.root / 'dry', True, 'all', True), 0)
        self.assertFalse((self.root / 'dry').exists())
