"""Read-only DEV HTTP checks; no deploy, login, token issuance or private data reads."""
import json
import os
import unittest
import urllib.error
import urllib.request
from urllib.parse import urlsplit

BASE = os.environ.get('BRIDGE_TEST_BASE_URL', '').rstrip('/')
ENABLED = os.environ.get('BRIDGE_RUN_DEV_HTTP') == 'yes'


@unittest.skipUnless(ENABLED, 'DEV HTTP tests pending; set BRIDGE_RUN_DEV_HTTP=yes')
class DevHTTPIntegration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        p = urlsplit(BASE)
        if (p.scheme != 'https' or p.hostname != 'dev.bridge.blacksheep-node-c04fe.com'
                or p.port not in (None, 443) or p.username or p.password
                or p.query or p.fragment or p.path):
            raise RuntimeError('Only the exact DEV HTTPS origin is permitted')

    def request(self, path, payload=None, bearer=None, form=None):
        headers = {'Accept': 'application/json, text/event-stream'}
        body = None
        if payload is not None:
            headers['Content-Type'] = 'application/json'
            body = json.dumps(payload).encode()
        if form is not None:
            headers['Content-Type'] = 'application/x-www-form-urlencoded'
            body = form.encode()
        if bearer:
            headers['Authorization'] = 'Bearer ' + bearer
        req = urllib.request.Request(BASE + path, data=body, headers=headers)
        # Reject redirects so a DEV test cannot silently move onto another host.
        class NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, *args, **kwargs):
                return None
        try:
            response = urllib.request.build_opener(NoRedirect).open(req, timeout=15)
        except urllib.error.HTTPError as error:
            response = error
        with response:
            raw = response.read(65537)
            self.assertLessEqual(len(raw), 65536)
            return response.status, response.headers, json.loads(raw)

    def test_authorization_metadata(self):
        status, headers, data = self.request('/.well-known/oauth-authorization-server')
        self.assertEqual(status, 200)
        self.assertEqual(data['issuer'], BASE)
        self.assertEqual(data['authorization_endpoint'], BASE + '/oauth/authorize')
        self.assertEqual(data['token_endpoint'], BASE + '/oauth/token')
        self.assertIn('S256', data['code_challenge_methods_supported'])

    def test_resource_metadata(self):
        status, headers, data = self.request('/.well-known/oauth-protected-resource')
        self.assertEqual(status, 200)
        self.assertEqual(data['authorization_servers'], [BASE])
        self.assertEqual(data['resource'], BASE + '/mcp')

    def test_mcp_initialize(self):
        status, headers, data = self.request('/mcp', {'jsonrpc': '2.0', 'id': 1, 'method': 'initialize', 'params': {'protocolVersion': '2025-03-26', 'capabilities': {}, 'clientInfo': {'name': 'integration-test', 'version': '1'}}})
        self.assertEqual(status, 200)
        self.assertEqual(data['id'], 1)
        self.assertIn('serverInfo', data['result'])

    def test_invalid_token_rejected(self):
        status, headers, data = self.request('/mcp', {'jsonrpc': '2.0', 'id': 2, 'method': 'tools/call', 'params': {'name': 'oauth_status', 'arguments': {}}}, bearer='invalid-integration-test-token')
        self.assertEqual(status, 401)
        self.assertIn('Bearer', headers.get('WWW-Authenticate', ''))

    def test_missing_token_rejected(self):
        status, headers, data = self.request('/mcp', {'jsonrpc': '2.0', 'id': 3, 'method': 'tools/call', 'params': {'name': 'oauth_status', 'arguments': {}}})
        self.assertEqual(status, 401)

    def test_incomplete_token_exchange_rejected(self):
        status, headers, data = self.request('/oauth/token', form='grant_type=authorization_code')
        self.assertEqual(status, 400)
        self.assertEqual(data['error'], 'invalid_request')


if __name__ == '__main__':
    unittest.main(verbosity=2)
