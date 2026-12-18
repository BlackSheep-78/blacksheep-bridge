"""Pure generic HTTPS Apache rendering tests; no privileged operations."""
import unittest
from services.https_vhost import render_dev_vhost


class VhostTests(unittest.TestCase):
    def setUp(self):
        self.plan = dict(environment="dev", ready_to_activate=False,
                         certificate_required=True, hostname="dev.alpha.example.com",
                         document_root="/srv/dev/alpha/public")

    def test_redirect_and_tls(self):
        result = render_dev_vhost(self.plan, "/etc/letsencrypt/live/dev.alpha.example.com")
        self.assertIn("Redirect 308 / https://dev.alpha.example.com/", result)
        self.assertIn("SSLEngine on", result)
        self.assertIn('DocumentRoot "/srv/dev/alpha/public"', result)

    def test_generic_other_project(self):
        self.plan.update(hostname="dev.beta.example.com", document_root="/srv/dev/beta/public")
        result = render_dev_vhost(self.plan, "/etc/letsencrypt/live/dev.beta.example.com")
        self.assertIn("dev.beta.example.com", result)
        self.assertIn("/srv/dev/beta/public", result)

    def test_live_rejected(self):
        self.plan["environment"] = "live"
        with self.assertRaises(ValueError):
            render_dev_vhost(self.plan, "/etc/letsencrypt/live/live.example.com")

    def test_injection_rejected(self):
        self.plan["document_root"] = '/srv/dev/alpha/public"\\nRequire all denied'
        with self.assertRaises(ValueError):
            render_dev_vhost(self.plan, "/etc/letsencrypt/live/dev.alpha.example.com")

    def test_certificate_path_rejected(self):
        with self.assertRaises(ValueError):
            render_dev_vhost(self.plan, "/tmp/unsafe")


if __name__ == "__main__":
    unittest.main()
