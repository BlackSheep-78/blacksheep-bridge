"""Regression coverage for independent DEV playbook discovery."""
import importlib.util
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

spec = importlib.util.spec_from_file_location(
    "deploy_manager", Path(__file__).parent / "services/deploy_manager.py"
)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class PlaybookDiscoveryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.manager = module.Manager.__new__(module.Manager)
        self.manager.repo = self.root
        self.manager.config = {"project": "blacksheep-core", "test_commands": []}
        self.manager.environment = "dev"
        self.manager.permissions = frozenset({"projects", "test"})

    def add_playbook(self):
        (self.root / "play.py").write_text("print('test')\n", encoding="utf-8")

    def test_dev_playbook_is_advertised_without_a_test_manifest(self):
        self.add_playbook()
        self.assertIn("test", self.manager.actions())

    def test_discovery_does_not_inspect_test_manifest_for_dev_playbook(self):
        self.add_playbook()
        original = Path.is_file
        def is_file(path):
            if path.name == "bridge-tests.json":
                self.fail("Playbook discovery must not inspect the test manifest")
            return original(path)
        with patch.object(Path, "is_file", is_file):
            self.assertIn("test", self.manager.actions())

    def test_live_playbook_does_not_advertise_test(self):
        self.add_playbook()
        self.manager.environment = "live"
        self.assertNotIn("test", self.manager.actions())
        with self.assertRaisesRegex(ValueError, "DEV only"):
            self.manager.run_repository_playbook({}, "unused")

    def test_playbook_does_not_grant_missing_test_permission(self):
        self.add_playbook()
        self.manager.permissions = frozenset({"projects"})
        self.assertNotIn("test", self.manager.actions())
        with self.assertRaisesRegex(ValueError, "not permitted"):
            self.manager.request({"action": "test", "suite": "playbook"})

    def test_missing_playbook_and_manifest_does_not_advertise_test(self):
        self.assertNotIn("test", self.manager.actions())

    def test_symlink_playbook_is_not_advertised_or_executed(self):
        (self.root / "other.py").write_text("", encoding="utf-8")
        (self.root / "play.py").symlink_to(self.root / "other.py")
        self.assertNotIn("test", self.manager.actions())
        with self.assertRaisesRegex(ValueError, "no safe root"):
            self.manager.run_repository_playbook({}, "unused")

    def test_legacy_manifest_still_advertises_test(self):
        (self.root / "bridge-tests.json").write_text("{}", encoding="utf-8")
        self.assertIn("test", self.manager.actions())


if __name__ == "__main__":
    unittest.main()
