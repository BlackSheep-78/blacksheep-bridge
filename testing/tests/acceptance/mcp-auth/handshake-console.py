#!/usr/bin/env python3
"""Console DEV MCP/OAuth probe. Tokens/codes stay in memory and are not printed."""
import argparse
import base64
import getpass
import hashlib
import json
import secrets
import sys
import urllib.error
import urllib.parse
import urllib.request

BASE = 'https://dev.bridge.blacksheep-node-c04fe.com'


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def request(path, payload=None, form=None, token=None):
    headers = {'Accept': 'application/json, text/event-stream'}
    data = None
    if payload is not None:
        data = json.dumps(payload).encode()
        headers['Content-Type'] = 'application/json'
    if form is not None:
        data = urllib.parse.urlencode(form).encode()
        headers['Content-Type'] = 'application/x-www-form-urlencoded'
    if token:
        headers['Authorization'] = 'Bearer ' + token
    req = urllib.request.Request(BASE + path, data=data, headers=headers)
    try:
        response = urllib.request.build_opener(NoRedirect).open(req, timeout=20)
    except urllib.error.HTTPError as error:
        response = error
    with response:
        raw = response.read(65537)
        if len(raw) > 65536:
            raise RuntimeError('Response too large')
        try:
            body = json.loads(raw)
        except ValueError:
            body = None
        return response.status, response.headers, body


def expect(condition, message):
    if not condition:
        raise RuntimeError(message)
    print('PASS:', message)


def rpc(method, params=None, token=None):
    return request('/mcp', payload={'jsonrpc': '2.0', 'id': 1, 'method': method, 'params': params or {}}, token=token)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--oauth', action='store_true', help='Interactive Google login using an already registered test client/callback')
    parser.add_argument('--client-id')
    parser.add_argument('--redirect-uri')
    args = parser.parse_args()
    print('DEV handshake probe:', BASE)
    status, _, resource = request('/.well-known/oauth-protected-resource')
    expect(status == 200 and isinstance(resource, dict) and resource.get('authorization_servers') == [BASE] and resource.get('resource') == BASE + '/mcp', 'OAuth resource discovery')
    status, _, metadata = request('/.well-known/oauth-authorization-server')
    expect(status == 200 and isinstance(metadata, dict) and metadata.get('issuer') == BASE and metadata.get('authorization_endpoint') == BASE + '/oauth/authorize' and metadata.get('token_endpoint') == BASE + '/oauth/token' and 'S256' in metadata.get('code_challenge_methods_supported', []), 'OAuth issuer, endpoints and PKCE discovery')
    status, _, body = rpc('initialize', {'protocolVersion': '2025-03-26', 'capabilities': {}, 'clientInfo': {'name': 'bridge-console-test', 'version': '1'}})
    expect(status == 200 and isinstance(body, dict) and 'serverInfo' in body.get('result', {}), 'MCP initialize')
    status, _, body = rpc('tools/list')
    tools = body.get('result', {}).get('tools', []) if isinstance(body, dict) else []
    expect(status == 200 and any(t.get('name') == 'oauth_status' for t in tools), 'Server advertises oauth_status')
    status, headers, _ = rpc('tools/call', {'name': 'oauth_status', 'arguments': {}})
    expect(status == 401 and 'Bearer' in headers.get('WWW-Authenticate', ''), 'Unauthenticated call rejected')
    if not args.oauth:
        print('PENDING: authenticated OAuth handshake. Re-run with --oauth using a registered test client ID and dedicated registered HTTPS callback.')
        return
    if not args.client_id or not args.redirect_uri:
        raise RuntimeError('--oauth requires --client-id and --redirect-uri. Use existing registered values; no configuration is changed by this script.')
    p = urllib.parse.urlsplit(args.redirect_uri)
    if p.scheme != 'https' or not p.hostname or p.username or p.password or p.fragment:
        raise RuntimeError('Expected a registered HTTPS callback URL')
    verifier = secrets.token_urlsafe(48)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip('=')
    state = secrets.token_urlsafe(32)
    query = urllib.parse.urlencode({'response_type': 'code', 'client_id': args.client_id, 'redirect_uri': args.redirect_uri, 'code_challenge': challenge, 'code_challenge_method': 'S256', 'state': state})
    url = BASE + '/oauth/authorize?' + query
    status, headers, _ = request('/oauth/authorize?' + query)
    location = urllib.parse.urlsplit(headers.get('Location', ''))
    expect(status in (302, 303) and location.scheme == 'https' and location.hostname == 'accounts.google.com', 'Authorization starts Google sign-in')
    print('Open this URL in your laptop browser, sign in and approve:')
    print(url)
    print('Use a dedicated registered test callback that lets you retrieve the redirected URL. Do not use a callback that automatically redeems the code.')
    callback = getpass.getpass('Paste the final callback URL (hidden; do not send it in chat): ')
    returned = urllib.parse.urlsplit(callback)
    expected = urllib.parse.urlsplit(args.redirect_uri)
    if (returned.scheme, returned.netloc, returned.path) != (expected.scheme, expected.netloc, expected.path):
        raise RuntimeError('Unexpected callback origin/path')
    values = urllib.parse.parse_qs(returned.query)
    if len(values.get('state', [])) != 1 or not secrets.compare_digest(values['state'][0], state):
        raise RuntimeError('Callback state mismatch')
    if len(values.get('code', [])) != 1:
        raise RuntimeError('Callback does not contain one authorization code')
    status, _, token = request('/oauth/token', form={'grant_type': 'authorization_code', 'client_id': args.client_id, 'redirect_uri': args.redirect_uri, 'code': values['code'][0], 'code_verifier': verifier})
    expect(status == 200 and isinstance(token, dict) and isinstance(token.get('access_token'), str) and token.get('token_type', '').lower() == 'bearer', 'PKCE authorization-code exchange')
    status, _, result = rpc('tools/call', {'name': 'oauth_status', 'arguments': {}}, token=token['access_token'])
    content = result.get('result', {}).get('content', []) if isinstance(result, dict) else []
    expect(status == 200 and any(item.get('text') == 'OAuth authentication verified' for item in content), 'Authenticated oauth_status call')
    print('SUCCESS: console OAuth handshake verified. This does not verify the installed ChatGPT plugin connection configuration.')


if __name__ == '__main__':
    try:
        main()
    except Exception as error:
        print('FAIL:', str(error), file=sys.stderr)
        sys.exit(1)
