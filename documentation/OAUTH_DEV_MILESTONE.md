# BlackSheep Bridge — DEV OAuth milestone

16 December 2026 — End-to-end protected dummy access verified.

## Working configuration
- MCP URL: https://dev.bridge.blacksheep-node-c04fe.com/mcp (no .php)
- OAuth 2.0 authorization code with PKCE S256; predefined client `bridge-chatgpt-dev`.
- Client secret: empty; token endpoint authentication: None.
- Default scopes: empty; dynamic registration and OIDC disabled.
- Authorization: https://dev.bridge.blacksheep-node-c04fe.com/oauth/authorize
- Token: https://dev.bridge.blacksheep-node-c04fe.com/oauth/token
- Server configuration: `/etc/blacksheep-bridge/oauth-dev.conf`.
- Redirect allowlist (exact matches, comma-separated): `https://chatgpt.com/connector_platform_oauth_redirect,https://chatgpt.com/connector/oauth/LyCVcz5jtQEc`.
- Back up configuration, validate with `apache2ctl configtest`, then reload Apache after changes. Recheck callback when recreating the plugin.

## Verification
Test 10 (`testing/tests/acceptance/mcp-auth/mcp_auth_0010.py`) passed: missing and invalid tokens rejected; valid token retrieved protected dummy data. Plain authorization URL output and more specific state diagnostics were introduced; the original state mismatch cause was not conclusively established.

Both protected resource metadata URLs (with and without `/mcp` suffix) returned HTTP 200; authorization server metadata returned HTTP 200; unauthenticated protected call returned HTTP 401.

After recreating the ChatGPT plugin with `/mcp` and allowlisting its new callback, the user reported successful connection. Direct ChatGPT `private_ping` returned:

```json
{"private":true,"message":"Authorized"}
```

## Next milestone
Test 11: authenticated read-only project discovery. Real project access, granular authorization, and production deployment remain unverified. Do not store access tokens or client secrets in this document.
