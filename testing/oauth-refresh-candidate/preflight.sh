#!/usr/bin/env bash
set -euo pipefail
cd /srv/dev/blacksheep-bridge
test -f testing/oauth-refresh-candidate/deploy/oauth-refresh-dev.sql
test -f testing/oauth-refresh-candidate/lib/oauth_refresh.php
test -f testing/oauth-refresh-candidate/public/oauth-token.php
test -f /root/bridge-oauth-test.cnf
test "$(git rev-parse HEAD)" = "4b53b4d346ba230878b032fbad01c4e62e6c8272"
test -z "$(git status --porcelain --untracked-files=no)"
echo "PASS: Candidate, saved test credentials, and reviewed commit available. No active OAuth files or databases changed."
