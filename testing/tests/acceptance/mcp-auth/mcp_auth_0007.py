"""MCP-AUTH-0007: Verify configured DEV OAuth client and callback."""
import re
import shlex
import unittest
from pathlib import Path

CONFIG = Path('/etc/blacksheep-bridge/oauth-dev.conf')
EXPECTED_CLIENT = 'bridge-chatgpt-dev'
EXPECTED_CALLBACK = 'https://chatgpt.com/connector_platform_oauth_redirect'
KEYS = ('BRIDGE_OAUTH_CLIENT_ID', 'BRIDGE_OAUTH_REDIRECT_URIS')


def read_config(path):
    values = {}
    for line in path.read_text(encoding='utf-8').splitlines():
        match = re.match(r'^\s*SetEnv\s+(BRIDGE_OAUTH_CLIENT_ID|BRIDGE_OAUTH_REDIRECT_URIS)\s+(.+)$', line)
        if not match:
            continue
        key, raw = match.groups()
        parts = shlex.split(raw, comments=True)
        if key in values or len(parts) != 1:
            raise ValueError('Duplicate or invalid directive: ' + key)
        values[key] = parts[0]
    return values


class Test(unittest.TestCase):
    url = ''

    def test_check(self):
        try:
            values = read_config(CONFIG)
        except (OSError, ValueError) as exc:
            self.fail('Cannot read DEV OAuth configuration: ' + type(exc).__name__)
        self.assertTrue(all(values.get(key) for key in KEYS),
                        'Required DEV OAuth directives missing')
        self.assertTrue(values[KEYS[0]] == EXPECTED_CLIENT,
                        'Configured DEV OAuth client ID does not match expected ID')
        callbacks = [uri.strip() for uri in values[KEYS[1]].split(',')]
        self.assertTrue(EXPECTED_CALLBACK in callbacks,
                        'Expected DEV callback is not allowlisted')
        print('DEV OAuth client and callback match configuration on disk.')
        print('Runtime configuration and OAuth handshake are not verified by this test.')


if __name__ == '__main__':
    unittest.main()
