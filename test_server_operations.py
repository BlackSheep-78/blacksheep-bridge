import unittest
from unittest.mock import Mock
from services.server_operations import inspect, COMMANDS

class ServerOperationsTests(unittest.TestCase):
    def test_dev_fixed_command(self):
        runner = Mock(return_value=Mock(returncode=0, stdout="ok", stderr=""))
        result = inspect("apache_vhosts", runner=runner)
        self.assertEqual(result["exit_code"], 0)
        self.assertEqual(runner.call_args.args[0], list(COMMANDS["apache_vhosts"]))
        self.assertEqual(runner.call_args.kwargs["timeout"], 15)
    def test_live_denied_without_execution(self):
        runner = Mock()
        with self.assertRaises(PermissionError):
            inspect("apache_vhosts", environment="live", runner=runner)
        runner.assert_not_called()
    def test_arbitrary_command_denied_without_execution(self):
        runner = Mock()
        with self.assertRaises(ValueError):
            inspect("bash", runner=runner)
        runner.assert_not_called()
    def test_output_is_bounded(self):
        runner = Mock(return_value=Mock(returncode=1, stdout="x"*20000, stderr="y"*8000))
        result = inspect("apache_configtest", runner=runner)
        self.assertEqual(len(result["stdout"]), 12000)
        self.assertEqual(len(result["stderr"]), 4000)
if __name__ == "__main__":
    unittest.main()
