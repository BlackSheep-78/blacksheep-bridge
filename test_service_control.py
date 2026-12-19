import importlib.util
import subprocess
import unittest
from pathlib import Path
from unittest.mock import patch, Mock

SPEC = importlib.util.spec_from_file_location("service_control", Path(__file__).parent / "services" / "service_control.py")
module = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(module)

class ServiceControlTests(unittest.TestCase):
    def test_rejects_unlisted_unit(self):
        with self.assertRaises(ValueError):
            module.execute("restart", "ssh.service")
    def test_rejects_unknown_action(self):
        with self.assertRaises(ValueError):
            module.execute("shell", "blacksheep-deploy-dev.service")
    def test_status_queries_systemd_and_instance(self):
        def fake_run(args, **kwargs):
            if "show" in args:
                return Mock(returncode=0, stdout="MainPID=42\nInvocationID=abc\nActiveEnterTimestampMonotonic=100\n", stderr="")
            return Mock(returncode=0, stdout="active\n", stderr="")
        result = module.execute("status", "blacksheep-deploy-dev.service", runner=fake_run)
        self.assertEqual(result["MainPID"], "42")
        self.assertEqual(result["InvocationID"], "abc")
    def test_restart_is_delayed_and_acknowledged(self):
        with patch.object(module.subprocess, "Popen", return_value=Mock(pid=123)) as popen:
            result = module.execute("restart", "blacksheep-deploy-dev.service")
        self.assertTrue(result["restart_scheduled"])
        self.assertFalse(result["restart_verified"])
        self.assertEqual(result["scheduler_pid"], 123)
        argv = popen.call_args.args[0]
        self.assertEqual(argv[:2], [module.sys.executable, "-c"])
        self.assertIn("time.sleep(3)", argv[2])
        self.assertIn("blacksheep-deploy-dev.service", argv[2])
        self.assertNotIn("shell=True", str(popen.call_args))

if __name__ == "__main__":
    unittest.main()
