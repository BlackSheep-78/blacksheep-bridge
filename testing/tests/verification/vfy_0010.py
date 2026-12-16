"""VFY-0010 — Worker bypassed commit guards detected."""
import run_legacy
import test_playbook
from run_legacy import *
from test_playbook import *

class Test(test_playbook.PlaybookTests):
    def test_worker_bypassed_commit_guards_detected(self):
        run.Acceptance.url = self.url
        original = run.importlib.util.spec_from_file_location
    
        def bypassed(*args, **kwargs):
            spec = original(*args, **kwargs)
            execute = spec.loader.exec_module
    
            def execute_without_guards(module):
                execute(module)
                module.Manager.commit_files = lambda manager, job: None
            spec.loader.exec_module = execute_without_guards
            return spec
        with mock.patch.object(run.importlib.util, 'spec_from_file_location', side_effect=bypassed):
            result = unittest.TextTestRunner(stream=io.StringIO()).run(unittest.TestSuite([run.Acceptance('test_AT_API_0040_commit_conflicts')]))
        self.assertFalse(result.wasSuccessful())
