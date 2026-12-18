"""DEV HTTPS activation transaction tests without Apache, certbot or systemd."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from services.https_activation import activate_dev_https


class ActivationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root / "alpha" / "public").mkdir(parents=True)
        (self.root / "beta" / "public").mkdir(parents=True)
        self.sites = self.root / "sites"
        self.enabled = self.root / "enabled"
        self.sites.mkdir()
        self.enabled.mkdir()
        self.config = dict(environment="dev", project_root=str(self.root),
                           https_dev_domains=["example.com"],
                           projects={x: {"repository": str(self.root / x)}
                                     for x in ("alpha", "beta")})

    def invoke(self, project="alpha", runner=None):
        return activate_dev_https(
            self.config, project, "dev." + project + ".example.com",
            "/etc/letsencrypt/live/dev." + project + ".example.com",
            sites=self.sites, enabled=self.enabled,
            runner=runner or (lambda argv: None))

    def test_two_registered_projects(self):
        with patch("services.https_activation.validate_certificate", side_effect=lambda h, p: Path(p)):
            self.assertTrue(self.invoke()["activated"])
            self.assertTrue(self.invoke("beta")["activated"])
        self.assertEqual(len(list(self.sites.glob("*.conf"))), 2)

    def test_failed_reload_rolls_back(self):
        calls = []
        def runner(argv):
            calls.append(argv)
            if len(calls) == 2:
                raise RuntimeError("reload failed")
        with patch("services.https_activation.validate_certificate", return_value=Path("/etc/letsencrypt/live/valid")):
            with self.assertRaisesRegex(RuntimeError, "reload failed"):
                self.invoke(runner=runner)
        self.assertFalse(list(self.sites.glob("*.conf")))
        self.assertFalse(list(self.enabled.glob("*.conf")))

    def test_existing_site_is_not_overwritten(self):
        (self.sites / "blacksheep-dev-alpha.conf").write_text("keep")
        with patch("services.https_activation.validate_certificate", return_value=Path("/etc/letsencrypt/live/valid")):
            with self.assertRaises(ValueError):
                self.invoke()
        self.assertEqual((self.sites / "blacksheep-dev-alpha.conf").read_text(), "keep")

    def test_live_config_rejected(self):
        self.config["environment"] = "live"
        with self.assertRaises(ValueError):
            self.invoke()


if __name__ == "__main__":
    unittest.main()
