"""MCP-AUTH-0009: Interactive DEV OAuth callback, PKCE exchange and MCP call."""
import base64
import getpass
import hashlib
import json
import secrets
import sys
import unittest
from urllib import parse, request, error
from mcp_auth_0007 import CONFIG, EXPECTED_CLIENT, EXPECTED_CALLBACK, KEYS, read_config

BASE = 'https://dev.bridge.blacksheep-node-c04fe.com'

class NoRedirect(request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None

class Test(unittest.TestCase):
    url = BASE

    def test_check(self):
        if not sys.stdin.isatty():
            self.skipTest('Interactive browser consent requires a terminal')
        config = read_config(CONFIG)
        self.assertTrue(config.get(KEYS[0]) == EXPECTED_CLIENT, 'DEV client mismatch')
        self.assertTrue(EXPECTED_CALLBACK in [v.strip() for v in config.get(KEYS[1], '').split(',')], 'DEV callback not allowlisted')
        verifier = secrets.token_urlsafe(48)
        state = secrets.token_urlsafe(32)
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip('=')
        query = parse.urlencode(dict(response_type='code', client_id=EXPECTED_CLIENT, redirect_uri=EXPECTED_CALLBACK, code_challenge=challenge, code_challenge_method='S256', state=state))
        print('\nOpen this authorization URL in your browser:\n' + BASE + '/oauth/authorize?' + query, flush=True)
        callback = parse.urlsplit(getpass.getpass('Paste final callback URL (hidden): ').strip())
        expected = parse.urlsplit(EXPECTED_CALLBACK)
        self.assertTrue((callback.scheme, callback.netloc, callback.path) == (expected.scheme, expected.netloc, expected.path) and not callback.fragment, 'Callback mismatch')
        params = parse.parse_qs(callback.query)
        self.assertTrue('error' not in params, 'OAuth consent returned an error')
        states, codes = params.get('state', []), params.get('code', [])
        self.assertTrue(len(states) == 1 and secrets.compare_digest(states[0], state), 'OAuth state mismatch')
        self.assertTrue(len(codes) == 1 and bool(codes[0]), 'Authorization code missing')
        opener = request.build_opener(NoRedirect)
        def post(path, payload, headers):
            try:
                with opener.open(request.Request(BASE + path, data=payload, headers=headers), timeout=20) as response:
                    return response.status, response.read(65537)
            except (error.URLError, OSError) as exc:
                self.fail('Request failed at ' + path + ': ' + str(getattr(exc, 'code', type(exc).__name__)))
        status, raw = post('/oauth/token', parse.urlencode(dict(grant_type='authorization_code', code=codes[0], redirect_uri=EXPECTED_CALLBACK, client_id=EXPECTED_CLIENT, code_verifier=verifier)).encode(), {'Content-Type':'application/x-www-form-urlencoded'})
        self.assertEqual(status, 200)
        try:
            token = json.loads(raw).get('access_token')
        except (ValueError, AttributeError):
            self.fail('Invalid token response')
        self.assertTrue(isinstance(token, str) and bool(token), 'Access token missing')
        status, raw = post('/mcp', json.dumps(dict(jsonrpc='2.0', id=2, method='tools/call', params=dict(name='oauth_status', arguments={}))).encode(), {'Content-Type':'application/json', 'Accept':'application/json, text/event-stream', 'Authorization':'Bearer '+token})
        self.assertEqual(status, 200)
        try:
            obj = json.loads(raw)
        except ValueError:
            self.fail('MCP response is not JSON')
        self.assertTrue(isinstance(obj, dict) and obj.get('id') == 2 and isinstance(obj.get('result'), dict) and not obj['result'].get('isError') and 'error' not in obj, 'Authenticated MCP call failed')
        print('OAuth callback, PKCE exchange and authenticated MCP call verified.')
