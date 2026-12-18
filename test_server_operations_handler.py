import unittest
from unittest.mock import Mock
from services.server_operations_handler import handle

class HandlerTests(unittest.TestCase):
    def setUp(self):
        self.runner = Mock(return_value=Mock(returncode=0, stdout="Syntax OK", stderr=""))
    def test_authorized_dev(self):
        result = handle({"environment":"dev","operation":"apache_configtest"},authorized=True,runner=self.runner)
        self.assertEqual(result["exit_code"], 0)
        self.assertEqual(self.runner.call_count, 1)
    def test_denied_caller(self):
        with self.assertRaises(PermissionError):
            handle({"environment":"dev","operation":"apache_configtest"},runner=self.runner)
        self.runner.assert_not_called()
    def test_denied_live(self):
        with self.assertRaises(PermissionError):
            handle({"environment":"live","operation":"apache_configtest"},authorized=True,runner=self.runner)
        self.runner.assert_not_called()
    def test_denied_extra_parameters(self):
        with self.assertRaises(ValueError):
            handle({"environment":"dev","operation":"apache_configtest","args":["-k","restart"]},authorized=True,runner=self.runner)
        self.runner.assert_not_called()
if __name__ == "__main__":
    unittest.main()
