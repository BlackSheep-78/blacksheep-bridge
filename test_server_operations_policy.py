import unittest
from services.server_operations_policy import validate_request

class PolicyTests(unittest.TestCase):
    def test_authorized_dev(self):
        self.assertEqual(validate_request({"environment":"dev","operation":"apache_vhosts"},authorized=True),"apache_vhosts")
    def test_unauthorized(self):
        with self.assertRaises(PermissionError):
            validate_request({"environment":"dev","operation":"apache_vhosts"})
    def test_live(self):
        with self.assertRaises(PermissionError):
            validate_request({"environment":"live","operation":"apache_vhosts"},authorized=True)
    def test_injection(self):
        with self.assertRaises(ValueError):
            validate_request({"environment":"dev","operation":"apache_vhosts; id"},authorized=True)
    def test_extra_fields(self):
        with self.assertRaises(ValueError):
            validate_request({"environment":"dev","operation":"apache_vhosts","command":"id"},authorized=True)
if __name__ == "__main__":
    unittest.main()
