"""Security regression tests for generic registered-project DEV HTTPS planning."""
import tempfile
import unittest
from pathlib import Path
from services.https_manager import validate_https_plan


class HttpsPlanTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        (root / "alpha" / "public").mkdir(parents=True)
        (root / "beta" / "public").mkdir(parents=True)
        self.config = {
            "environment": "dev", "project_root": str(root),
            "https_dev_domains": ["blacksheep-node-c04fe.com"],
            "projects": {
                name: {"repository": str(root / name)}
                for name in ("alpha", "beta")
            },
        }

    def test_multiple_registered_projects(self):
        for name in ("alpha", "beta"):
            plan = validate_https_plan(self.config, name, "dev." + name + ".blacksheep-node-c04fe.com")
            self.assertEqual(plan["project"], name)
            self.assertFalse(plan["ready_to_activate"])

    def test_unregistered_project_rejected(self):
        with self.assertRaisesRegex(ValueError, "not registered"):
            validate_https_plan(self.config, "unknown", "dev.unknown.blacksheep-node-c04fe.com")

    def test_live_rejected(self):
        with self.assertRaises(ValueError):
            validate_https_plan(self.config, "alpha", "dev.alpha.blacksheep-node-c04fe.com", environment="live")
        with self.assertRaises(ValueError):
            validate_https_plan(self.config, "alpha", "live.alpha.blacksheep-node-c04fe.com")

    def test_outside_namespace_rejected(self):
        with self.assertRaisesRegex(ValueError, "namespace"):
            validate_https_plan(self.config, "alpha", "dev.alpha.example.com")

    def test_symlink_checkout_rejected(self):
        root = Path(self.config["project_root"])
        (root / "alias").symlink_to(root / "alpha", target_is_directory=True)
        self.config["projects"]["alias"] = {"repository": str(root / "alias")}
        with self.assertRaises(ValueError):
            validate_https_plan(self.config, "alias", "dev.alias.blacksheep-node-c04fe.com")

    def test_missing_public_directory_rejected(self):
        root = Path(self.config["project_root"])
        (root / "beta" / "public").rmdir()
        with self.assertRaises(ValueError):
            validate_https_plan(self.config, "beta", "dev.beta.blacksheep-node-c04fe.com")


if __name__ == "__main__":
    unittest.main()
