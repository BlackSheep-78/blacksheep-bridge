"""MCP-AUTH-0010: Protected DEV project access."""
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
        params = parse.parse_qs(callback.query, keep_blank_values=True)
        self.assertTrue('error' not in params, 'OAuth consent returned an error')
        states, codes = params.get('state', []), params.get('code', [])
        self.assertTrue(bool(states), 'OAuth callback state missing')
        self.assertEqual(len(states), 1, 'OAuth callback contains multiple state parameters')
        self.assertTrue(bool(states[0]), 'OAuth callback state empty')
        self.assertTrue(secrets.compare_digest(states[0], state), 'OAuth callback state differs from current authorization request')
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
        def private_ping(bearer):
            headers = {'Content-Type': 'application/json', 'Accept': 'application/json'}
            if bearer is not None:
                headers['Authorization'] = 'Bearer ' + bearer
            payload = json.dumps(dict(jsonrpc='2.0', id=10, method='tools/call', params=dict(name='private_ping', arguments={}))).encode()
            try:
                with opener.open(request.Request(BASE + '/mcp', data=payload, headers=headers), timeout=20) as response:
                    return response.status, response.read(65537)
            except error.HTTPError as exc:
                return exc.code, exc.read(65537)
            except (error.URLError, OSError):
                self.fail('Protected dummy request failed')
        for label, bearer in [('missing', None), ('invalid', secrets.token_urlsafe(32))]:
            status, _ = private_ping(bearer)
            self.assertIn(status, (401, 403), label + ' token was not rejected')
            print(label + ' token rejected')
        status, raw = private_ping(token)
        self.assertEqual(status, 200)
        obj = json.loads(raw)
        result = obj.get('result', {})
        self.assertTrue(obj.get('id') == 10 and 'error' not in obj and not result.get('isError'), 'Protected private_ping tool unavailable or denied')
        data = result.get('structuredContent')
        if data is None:
            content = result.get('content', [])
            self.assertTrue(bool(content), 'No dummy data returned')
            data = json.loads(content[0].get('text', ''))
        self.assertTrue(isinstance(data, dict) and data.get('private') is True and data.get('message') == 'Authorized', 'Dummy response mismatch')
        print('Valid OAuth token retrieved protected dummy data.')
