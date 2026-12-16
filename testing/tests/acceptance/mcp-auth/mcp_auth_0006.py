"""MCP-AUTH-0006: Verify DEV OAuth authorization redirects to Google with PKCE S256."""
import base64
import hashlib
import secrets
import unittest
from urllib import error, parse, request
from mcp_auth_0007 import CONFIG, EXPECTED_CLIENT, EXPECTED_CALLBACK, KEYS, read_config

class NoRedirect(request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None

class Test(unittest.TestCase):
    url = 'https://dev.bridge.blacksheep-node-c04fe.com'

    def test_check(self):
        try:
            values = read_config(CONFIG)
        except (OSError, ValueError) as exc:
            self.fail('Cannot read DEV OAuth configuration: ' + type(exc).__name__)
        client_id = values.get(KEYS[0], '')
        self.assertTrue(client_id == EXPECTED_CLIENT, 'Unexpected DEV OAuth client ID')
        callbacks = [uri.strip() for uri in values.get(KEYS[1], '').split(',')]
        self.assertIn(EXPECTED_CALLBACK, callbacks, 'Expected DEV callback is not allowlisted')
        redirect_uri = EXPECTED_CALLBACK
        base = self.url.rstrip('/')
        self.assertEqual(parse.urlsplit(base).scheme, 'https')
        callback = parse.urlsplit(redirect_uri)
        self.assertEqual(callback.scheme, 'https', 'Test callback must be HTTPS')
        self.assertTrue(callback.hostname and not callback.username and not callback.fragment)
        verifier = secrets.token_urlsafe(48)
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip('=')
        query = parse.urlencode({
            'response_type': 'code', 'client_id': client_id,
            'redirect_uri': redirect_uri, 'code_challenge': challenge,
            'code_challenge_method': 'S256', 'state': secrets.token_urlsafe(32)
        })
        req = request.Request(base + '/oauth/authorize?' + query, headers={'Accept': 'text/html'})
        try:
            with request.build_opener(NoRedirect).open(req, timeout=15) as resp:
                status, headers = resp.status, resp.headers
        except error.HTTPError as exc:
            status, headers = exc.code, exc.headers
            exc.close()
        self.assertIn(status, (302, 303), 'Expected Google authorization redirect, HTTP %s' % status)
        destination = parse.urlsplit(headers.get('Location', ''))
        self.assertEqual(destination.scheme, 'https')
        self.assertEqual(destination.hostname, 'accounts.google.com', 'Expected redirect to Google authorization')
