"""VFY-0048 — Plain output and long values."""
import run_legacy
import test_playbook
from run_legacy import *
from test_playbook import *

class Test(test_playbook.ConsoleOutputTests):
    def test_plain_output_and_long_values(self):
        from play import ConsoleTable
        output = io.StringIO()
        key = 'x' * 100
        table = ConsoleTable([(key, {})], 'never', output)
        table.row(key, 'test_AT_API_0001_discovery', 'skipped', 'token missing')
        self.assertNotIn('\x1b', output.getvalue())
        self.assertIn('...', output.getvalue())
        self.assertIn('SKIP', output.getvalue())
