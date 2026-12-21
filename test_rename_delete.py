import hashlib
import tempfile
import unittest
from pathlib import Path

from services.file_access import Files


class RenameDeleteTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.files = Files(self.root)

    def create(self, name="original.txt", content="sample"):
        path = self.root / name
        path.write_text(content)
        return hashlib.sha256(content.encode()).hexdigest()

    def test_rename_preserves_content_and_removes_source(self):
        digest = self.create()
        result = self.files.rename({"path": "original.txt", "destination": "renamed.txt", "expected_sha256": digest})
        self.assertTrue(result["renamed"])
        self.assertFalse((self.root / "original.txt").exists())
        self.assertEqual((self.root / "renamed.txt").read_text(), "sample")

    def test_rename_rejects_existing_destination(self):
        digest = self.create()
        (self.root / "renamed.txt").write_text("keep")
        with self.assertRaises(ValueError):
            self.files.rename({"path": "original.txt", "destination": "renamed.txt", "expected_sha256": digest})
        self.assertEqual((self.root / "renamed.txt").read_text(), "keep")
        self.assertTrue((self.root / "original.txt").exists())

    def test_rename_rejects_stale_digest(self):
        self.create()
        with self.assertRaises(ValueError):
            self.files.rename({"path": "original.txt", "destination": "renamed.txt", "expected_sha256": "0" * 64})
        self.assertTrue((self.root / "original.txt").exists())
        self.assertFalse((self.root / "renamed.txt").exists())

    def test_rename_detects_source_replacement_after_link(self):
        from unittest.mock import patch
        import os
        digest = self.create()
        original_link = os.link

        def link_then_replace(src, dst, **kwargs):
            result = original_link(src, dst, **kwargs)
            (self.root / "original.txt").unlink()
            (self.root / "original.txt").write_text("replacement")
            return result

        with patch("services.file_access.os.link", side_effect=link_then_replace):
            with self.assertRaises(ValueError):
                self.files.rename({"path": "original.txt", "destination": "renamed.txt", "expected_sha256": digest})
        self.assertEqual((self.root / "original.txt").read_text(), "replacement")
        self.assertFalse((self.root / "renamed.txt").exists())

    def test_delete_removes_only_matching_file(self):
        digest = self.create()
        result = self.files.delete({"path": "original.txt", "expected_sha256": digest})
        self.assertTrue(result["deleted"])
        self.assertFalse((self.root / "original.txt").exists())

    def test_delete_rejects_stale_digest(self):
        self.create()
        with self.assertRaises(ValueError):
            self.files.delete({"path": "original.txt", "expected_sha256": "0" * 64})
        self.assertTrue((self.root / "original.txt").exists())

    def test_operations_reject_path_traversal(self):
        digest = self.create()
        for operation, args in (
            (self.files.rename, {"path": "../original.txt", "destination": "renamed.txt", "expected_sha256": digest}),
            (self.files.rename, {"path": "original.txt", "destination": "../renamed.txt", "expected_sha256": digest}),
            (self.files.delete, {"path": "../original.txt", "expected_sha256": digest}),
        ):
            with self.subTest(args=args), self.assertRaises(ValueError):
                operation(args)
        self.assertTrue((self.root / "original.txt").exists())

    def test_operations_reject_symlink_source(self):
        self.create()
        (self.root / "link.txt").symlink_to(self.root / "original.txt")
        digest = hashlib.sha256(b"sample").hexdigest()
        for operation, args in (
            (self.files.rename, {"path": "link.txt", "destination": "renamed.txt", "expected_sha256": digest}),
            (self.files.delete, {"path": "link.txt", "expected_sha256": digest}),
        ):
            with self.subTest(args=args), self.assertRaises((ValueError, OSError)):
                operation(args)
        self.assertTrue((self.root / "link.txt").is_symlink())
        self.assertTrue((self.root / "original.txt").exists())


if __name__ == "__main__":
    unittest.main()
