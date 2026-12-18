"""Regression tests for repository-defined Bridge test permissions and validation."""
import json
import tempfile
import unittest
from pathlib import Path
from services.repository_tests import approved_test_commands


class RepositoryManifestSecurityTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root / "tests/unit").mkdir(parents=True)
        (self.root / "tests/unit/test_safe.py").write_text("import unittest\n")
        self.manifest = self.root / "bridge-tests.json"

    def check_rejected(self, data):
        self.manifest.write_text(json.dumps(data))
        with self.assertRaises(ValueError):
            approved_test_commands(self.root)

    def test_missing_manifest_rejected(self):
        with self.assertRaises(ValueError):
            approved_test_commands(self.root)

    def test_valid_unit_test_command_is_fixed_argv(self):
        self.manifest.write_text(json.dumps({"version": 1, "tests": ["tests/unit/test_safe.py"]}))
        self.assertEqual(approved_test_commands(self.root),
                         [["/usr/bin/python3", "-m", "unittest", "-q", "tests.unit.test_safe"]])

    def test_invalid_versions_and_fields_rejected(self):
        for data in ({"version": 2, "tests": ["tests/unit/test_safe.py"]},
                     {"version": 1, "tests": ["tests/unit/test_safe.py"], "shell": "true"},
                     {"version": 1}, []):
            with self.subTest(data=data):
                self.check_rejected(data)

    def test_invalid_test_collections_rejected(self):
        for tests in ([], "tests/unit/test_safe.py", [4], ["tests/unit/test_safe.py"] * 101):
            with self.subTest(tests=str(tests)[:40]):
                self.check_rejected({"version": 1, "tests": tests})

    def test_command_injection_and_traversal_rejected(self):
        for name in ("../tests/unit/test_safe.py", "/tests/unit/test_safe.py",
                     "tests/unit/test_safe.py;id", "tests/unit/test_safe.py --help",
                     "tests/unit/test_safe.py\n", "tests/unit/other.py"):
            with self.subTest(name=name):
                self.check_rejected({"version": 1, "tests": [name]})

    def test_manifest_symlink_rejected(self):
        real = self.root / "real.json"
        real.write_text(json.dumps({"version": 1, "tests": ["tests/unit/test_safe.py"]}))
        self.manifest.symlink_to(real)
        with self.assertRaises(ValueError):
            approved_test_commands(self.root)

    def test_duplicate_test_rejected(self):
        self.check_rejected({"version": 1, "tests": ["tests/unit/test_safe.py"] * 2})


if __name__ == "__main__":
    unittest.main()
