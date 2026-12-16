"""MCP-AUTH-0008: Read-only inventory of the DEV OAuth configuration."""
import unittest
from mcp_auth_0007 import CONFIG, KEYS, read_config


class Test(unittest.TestCase):
    url = ''

    def test_check(self):
        print('DEV OAuth configuration source:', CONFIG)
        try:
            values = read_config(CONFIG)
        except (OSError, ValueError) as exc:
            self.fail('Cannot read DEV OAuth configuration: ' + type(exc).__name__)
        for key in KEYS:
            present = bool(values.get(key, '').strip())
            print('{}: {}'.format(key, 'PRESENT' if present else 'MISSING'))
            self.assertTrue(present, 'Missing DEV configuration directive: ' + key)
        print('DEV configuration inventory complete; no shell exports required.')
        print('Diagnostic only: full OAuth login and token exchange are not verified.')


if __name__ == '__main__':
    unittest.main()
