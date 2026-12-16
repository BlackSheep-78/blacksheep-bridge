"""VFY-0052 — Console wrapper and nested metadata."""
import run_legacy
import test_playbook
from run_legacy import *
from test_playbook import *

class Test(test_playbook.CredentialSafetyTests):
    def test_console_wrapper_and_nested_metadata(self):
        import history
        import sys
        history.register_secret(self.secret)
    
        @history.secure_output
        def emit():
            print('response: ' + self.secret)
            print('error: ' + self.secret, file=sys.stderr)
        output = io.StringIO()
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
            emit()
        self.assertNotIn(self.secret, output.getvalue())
        self.assertEqual(history.redact({'nested': [self.secret]}), {'nested': ['[REDACTED]']})
