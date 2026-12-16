"""MCP-AUTH-0006: Verify DEV OAuth authorization redirects to Google with PKCE S256."""
import base64
import hashlib
import os
import secrets
import unittest
from urllib import error, parse, request

class NoRedirect(request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None

class Test(unittest.TestCase):
    url = 'https://dev.bridge.blacksheep-node-c04fe.com'

    def test_check(self):
        client_id = os.environ.get('BRIDGE_OAUTH_CLIENT_ID', '').strip()
        redirect_uri = os.environ.get('BRIDGE_OAUTH_TEST_REDIRECT_URI', '').strip()
        if not client_id or not redirect_uri:
            self.skipTest('Set BRIDGE_OAUTH_CLIENT_ID and BRIDGE_OAUTH_TEST_REDIRECT_URI for registered DEV test client')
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
