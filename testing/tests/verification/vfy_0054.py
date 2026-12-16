"""VFY-0054 — Table counts failures subtests skips and report."""
import run_legacy
import test_playbook
from run_legacy import *
from test_playbook import *

class Test(test_playbook.VerificationTableTests):
    def test_table_counts_failures_subtests_skips_and_report(self):
        from play import verify
    
        class Sample(unittest.TestCase):
    
            def test_pass(self):
                pass
    
            def test_fail(self):
                self.fail('expected diagnostic')
    
            def test_skip(self):
                self.skipTest('not configured')
    
            def test_subtest(self):
                with self.subTest(value=1):
                    self.assertEqual(1, 2)
        with tempfile.TemporaryDirectory() as root:
            output = io.StringIO()
            suite = unittest.TestLoader().loadTestsFromTestCase(Sample)
            with contextlib.redirect_stdout(output):
                status = verify(root, 'always', suite)
            self.assertEqual(status, 1)
            text = output.getvalue()
            self.assertIn('HOST', text)
            self.assertIn('VFY-0001', text)
            self.assertIn('\x1b[32m', text)
            self.assertIn('\x1b[31m', text)
            self.assertIn('1 OK, 2 failed, 0 errors, 1 skipped', text)
            report = json.loads(next((Path(root) / 'verification').glob('*.json')).read_text())
            self.assertEqual(len(report['tests']), 4)
            self.assertTrue(all(('source_id' in row for row in report['tests'])))
