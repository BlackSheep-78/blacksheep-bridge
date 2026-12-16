"""VFY-0047 — Alignment color alias and failure."""
import run_legacy
import test_playbook
from run_legacy import *
from test_playbook import *

class Test(test_playbook.ConsoleOutputTests):
    def test_alignment_color_alias_and_failure(self):
        from play import ConsoleTable
        import re
        output = io.StringIO()
        table = ConsoleTable([('long-hostname.example', {'alias': 'dev'})], 'always', output)
        table.header()
        table.row('long-hostname.example', 'test_AT_API_0001_discovery', 'passed')
        table.row('long-hostname.example', 'test_AT_API_0002_php_health', 'failed', 'AssertionError: unavailable')
        text = output.getvalue()
        self.assertIn('\x1b[32m', text)
        self.assertIn('\x1b[31m', text)
        lines = re.sub('\\x1b\\[[0-9;]*m', '', text).splitlines()
        self.assertEqual(lines[2].index('OK'), lines[3].index('FAIL'))
        self.assertTrue(lines[2].startswith('dev '))
        self.assertIn('AssertionError: unavailable', text)
