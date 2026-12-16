# BlackSheep Bridge — server path inventory
Updated: 2026-12-16

## Confirmed DEV paths
| Path | Purpose |
|---|---|
| `/srv/dev/blacksheep-bridge/` | DEV repository |
| `/etc/blacksheep-bridge/oauth-dev.conf` | DEV OAuth configuration; contains client ID setting |
| `/etc/blacksheep-bridge/oauth-dev.conf.before-email-fix.bak` | Configuration backup; may contain secrets |
| `/srv/dev/blacksheep-bridge/public/oauth-authorize.php` | Authorization endpoint |
| `/srv/dev/blacksheep-bridge/public/oauth-token.php` | Token endpoint |
| `/srv/dev/blacksheep-bridge/lib/oauth_pkce.php` | OAuth/PKCE helper |
| `/srv/dev/blacksheep-bridge/lib/oauth_guard.php` | Authentication guard |
| `/srv/dev/blacksheep-bridge/testing/tests/acceptance/mcp-auth/` | MCP authentication tests |
| `/srv/dev/blacksheep-bridge/testing/tests/acceptance/mcp-auth/mcp_auth_0007.py` | Test 7 |
| `/srv/dev/blacksheep-bridge/testing/playbooks/mcp-auth.json` | Authentication test playbook |
| `/srv/dev/blacksheep-bridge/testing/reports/` | Test reports |
| `/srv/dev/blacksheep-bridge/tests/bridge_integration/test_oauth_store_dev.php` | DEV OAuth storage test |

## Locations still to verify
- OAuth database and its storage directory.
- Active Apache DEV virtual host and configuration include chain.
- Installed service unit files, logs, certificate paths and secret directories.
- LIVE repository, configuration and database paths (do not modify during DEV work).

## Maintenance rule
Record every new or relocated server file in this inventory or the repository FILE_MAP.md before closing the deployment task. Record environment, purpose, owner, permissions and verification status when known. Never record secret values. Do not assume a backup is active configuration. This inventory is partial; no server files were changed.
