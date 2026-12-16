"""MCP-AUTH-0007: Validate DEV OAuth test-client configuration safely !!."""
import os
import unittest
from urllib.parse import urlsplit

REQUIRED = ("BRIDGE_OAUTH_CLIENT_ID", "BRIDGE_OAUTH_TEST_REDIRECT_URI")

class Test(unittest.TestCase):
    url = ""

    def test_check(self):
        values = {name: os.environ.get(name, "").strip() for name in REQUIRED}
        missing = [name for name, value in values.items() if not value]
        self.assertFalse(
            missing,
            "DEV OAuth test configuration missing: " + ", ".join(missing)
            + ". Supply a registered DEV client and its approved callback URI "
              "to the test process; do not expose credentials in logs."
        )

        client_id = values["BRIDGE_OAUTH_CLIENT_ID"]
        self.assertFalse(any(c.isspace() for c in client_id),
                         "OAuth client ID contains whitespace")

        callback = urlsplit(values["BRIDGE_OAUTH_TEST_REDIRECT_URI"])
        self.assertEqual(callback.scheme, "https",
                         "DEV test callback must use HTTPS")
        self.assertTrue(callback.hostname,
                        "DEV test callback must have a hostname")
        self.assertIsNone(callback.username,
                          "DEV test callback must not contain userinfo")
        self.assertIsNone(callback.password,
                          "DEV test callback must not contain userinfo")
        self.assertFalse(callback.fragment,
                         "DEV test callback must not contain a fragment")
        self.assertFalse(callback.query,
                         "DEV test callback should not contain a query string")
        print("DEV OAuth test-client configuration: present and structurally valid")
        print("Client registration and redirect allowlisting are not verified by this test.")
