"""MCP-AUTH-0008: Read-only inventory of DEV OAuth configuration sources."""
import os
import re
import unittest
from pathlib import Path

class Test(unittest.TestCase):
    url = ""
    def test_check(self):
        names = ("BRIDGE_OAUTH_CLIENT_ID", "BRIDGE_OAUTH_TEST_REDIRECT_URI")
        for name in names:
            print("ENV {}: {}".format(name, "PRESENT" if os.environ.get(name, "").strip() else "MISSING"))
        # Inspect only explicitly scoped DEV files. Never print values or secrets.
        candidates = (
            Path("/srv/dev/blacksheep-bridge/.env"),
            Path("/srv/dev/blacksheep-bridge/.env.dev"),
            Path("/srv/dev/blacksheep-bridge/config/oauth.json"),
            Path("/srv/dev/blacksheep-bridge/config/oauth.php"),
            Path("/srv/apps/bridge/dev/.env"),
            Path("/srv/apps/bridge/dev/app/.env"),
        )
        for path in candidates:
            if not path.is_file():
                continue
            print("DEV config file found:", path)
            try:
                data = path.read_text(encoding="utf-8", errors="replace")
            except (OSError, UnicodeError):
                print("  Not readable (no contents shown)")
                continue
            for name in names:
                found = bool(re.search(r"(?<![A-Z0-9_])" + re.escape(name) + r"\b", data))
                print("  {}: {}".format(name, "KEY PRESENT" if found else "KEY ABSENT"))
        print("Diagnostic only: a key's presence does not prove the OAuth client is registered.")
        print("Next: locate/verify DEV OAuth client registration and approved redirect URI; set test environment securely.")
