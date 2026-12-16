"""VFY-0051 — Failed assertion console and reports are redacted."""
import run_legacy
import test_playbook
from run_legacy import *
from test_playbook import *

class Test(test_playbook.CredentialSafetyTests):
    def test_failed_assertion_console_and_reports_are_redacted(self):
        import history
        history.register_secret(self.secret)
        secret = self.secret
    
        class LeakingCase(unittest.TestCase):
    
            def test_AT_API_9999_leak(self):
                self.fail('server echoed ' + secret)
        output = io.StringIO()
        result = unittest.TextTestRunner(stream=output, verbosity=2, resultclass=history.RecordedResult).run(unittest.TestSuite([LeakingCase('test_AT_API_9999_leak')]))
        self.assertNotIn(secret, output.getvalue())
        self.assertIn('[REDACTED]', output.getvalue())
        history.save_report(self.root / 'results', 'dev', 'http://dev.local/', None, result)
        for path in (self.root / 'results').rglob('*.json'):
            self.assertNotIn(secret, path.read_text())
        self.assertIn('[REDACTED]', next((self.root / 'results/details').glob('*.json')).read_text())
