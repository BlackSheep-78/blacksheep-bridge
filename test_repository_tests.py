import json
import tempfile
import unittest
from pathlib import Path
from services.repository_tests import approved_test_commands


class RepositoryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        (self.root / "tests/acceptance").mkdir(parents=True)
        (self.root / "tests/acceptance/test_https.py").write_text("")

    def manifest(self, data):
        (self.root / "bridge-tests.json").write_text(json.dumps(data))

    def test_approved(self):
        self.manifest({"version": 1, "tests": ["tests/acceptance/test_https.py"]})
        self.assertEqual(approved_test_commands(self.root), [
            ["/usr/bin/python3", "tests/acceptance/test_https.py", "--host", "storm.blacksheep-node-c04fe.com", "--loopback"]
        ])

    def test_reject_shell_and_traversal(self):
        for name in ("../../etc/passwd", "tests/acceptance/test_https.py;id", "scripts/run.sh"):
            self.manifest({"version": 1, "tests": [name]})
            with self.assertRaises(ValueError):
                approved_test_commands(self.root)

    def test_reject_duplicate(self):
        self.manifest({"version": 1, "tests": ["tests/acceptance/test_https.py"] * 2})
        with self.assertRaises(ValueError):
            approved_test_commands(self.root)

    def test_reject_symlink(self):
        (self.root / "tests/acceptance/test_https.py").unlink()
        (self.root / "tests/acceptance/test_https.py").symlink_to("/etc/passwd")
        self.manifest({"version": 1, "tests": ["tests/acceptance/test_https.py"]})
        with self.assertRaises(ValueError):
            approved_test_commands(self.root)


if __name__ == "__main__":
    unittest.main()
