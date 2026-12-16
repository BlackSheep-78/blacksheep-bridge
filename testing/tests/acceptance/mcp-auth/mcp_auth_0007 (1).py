"""Check DEV OAuth test client configuration without disclosing values."""
import os
import unittest
class Test(unittest.TestCase):
    url = ''
    def test_check(self):
        required=('BRIDGE_OAUTH_CLIENT_ID','BRIDGE_OAUTH_TEST_REDIRECT_URI')
        missing=[key for key in required if not os.getenv(key,'').strip()]
        self.assertFalse(missing,'Missing DEV OAuth configuration: '+', '.join(missing))
