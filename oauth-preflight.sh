#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
for file in public/mcp.php public/oauth-authorize.php public/oauth-token.php public/oauth-metadata.php public/oauth-protected-resource-metadata.php lib/oauth_store.php lib/oauth_guard.php lib/oauth_pkce.php; do
  test -f "$ROOT/$file" || { printf 'MISSING %s\n' "$file"; exit 1; }
  php -l "$ROOT/$file" >/dev/null
  printf 'PASS syntax %s\n' "$file"
done
bash -n "$ROOT/install-bridge.sh"
for route in '/mcp' '/oauth/authorize' '/oauth/token' '/.well-known/oauth-authorization-server' '/.well-known/oauth-protected-resource'; do
  grep -Fq "Alias \"$route\"" "$ROOT/install-bridge.sh" || { printf 'MISSING route %s\n' "$route"; exit 1; }
  printf 'PASS installer route %s\n' "$route"
done
printf 'PASS static preflight; NOT a live OAuth handshake test\n'
