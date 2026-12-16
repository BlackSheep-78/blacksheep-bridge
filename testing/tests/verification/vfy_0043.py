"""VFY-0043 — Subtest failures record one case."""
import run_legacy
import test_playbook
from run_legacy import *
from test_playbook import *

class Test(test_playbook.PlaybookTests):
    def test_subtest_failures_record_one_case(self):
    
        class Probe(unittest.TestCase):
    
            def test_AT_API_9999_probe(self):
                for value in (1, 2):
                    with self.subTest(value=value):
                        self.fail('expected fixture failure')
        result = unittest.TextTestRunner(stream=io.StringIO(), resultclass=history.RecordedResult).run(unittest.defaultTestLoader.loadTestsFromTestCase(Probe))
        self.assertFalse(result.wasSuccessful())
        self.assertEqual(len(result.records), 1)
        self.assertEqual(result.records[0]['outcome'], 'failed')
