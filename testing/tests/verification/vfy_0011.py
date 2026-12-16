"""VFY-0011 — Worker missing recovery detected."""
import run_legacy
import test_playbook
from run_legacy import *
from test_playbook import *

class Test(test_playbook.PlaybookTests):
    def test_worker_missing_recovery_detected(self):
        run.Acceptance.url = self.url
        original = run.importlib.util.spec_from_file_location
    
        def broken_recovery(*args, **kwargs):
            spec = original(*args, **kwargs)
            execute = spec.loader.exec_module
    
            def execute_without_recovery(module):
                execute(module)
                module.Manager.recover = lambda manager: None
            spec.loader.exec_module = execute_without_recovery
            return spec
        with mock.patch.object(run.importlib.util, 'spec_from_file_location', side_effect=broken_recovery):
            result = unittest.TextTestRunner(stream=io.StringIO()).run(unittest.TestSuite([run.Acceptance('test_AT_API_0048_recovery_and_concurrency')]))
        self.assertFalse(result.wasSuccessful())
