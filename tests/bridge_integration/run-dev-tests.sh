#!/usr/bin/env bash
# Verify the installed DEV instance. Does not install, reload or deploy anything.
set -Eeuo pipefail
TEST_ROOT=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
APP_ROOT=${1:?Usage: bash run-dev-tests.sh /absolute/path/to/dev/repo}
python3 - "$APP_ROOT" <<'PY'
import json,sys
from pathlib import Path
root=Path(sys.argv[1])
if not root.is_absolute() or root.is_symlink():
 raise SystemExit('Expected an absolute non-symlink DEV application path')
root=root.resolve()
c=json.loads((root/'var/config/instance.json').read_text())
if c.get('environment')!='dev' or c.get('api_url','').rstrip('/')!='https://dev.bridge.blacksheep-node-c04fe.com':
 raise SystemExit('Refusing to test an instance other than the exact DEV HTTPS endpoint')
if Path(c['application_root']).resolve()!=root:
 raise SystemExit('Configuration does not belong to this checkout')
print('Confirmed DEV checkout')
PY
export BRIDGE_TEST_SOURCE_ROOT="$APP_ROOT"
export PYTHONDONTWRITEBYTECODE=1
for binary in python3 php git; do command -v "$binary" >/dev/null || { echo "Missing runtime: $binary"; exit 2; }; done
for source in "$APP_ROOT"/public/*.php "$APP_ROOT"/lib/*.php; do php -l "$source"; done
php -l "$TEST_ROOT/test_oauth_store_dev.php"
bash -n "$APP_ROOT/install-bridge.sh"
bash -n "$APP_ROOT/install-deploy.sh"
export BRIDGE_RUN_DEV_HTTP=yes
export BRIDGE_TEST_BASE_URL=https://dev.bridge.blacksheep-node-c04fe.com
python3 -m unittest discover -s "$TEST_ROOT" -p 'test_*.py' -v
if [[ ${BRIDGE_RUN_DB_TESTS:-no} == yes ]]; then
 BRIDGE_TEST_ENVIRONMENT=dev BRIDGE_TEST_DISPOSABLE_DB=yes php "$TEST_ROOT/test_oauth_store_dev.php"
else
 echo 'PENDING: disposable OAuth database test. Set BRIDGE_RUN_DB_TESTS=yes and dedicated bridge_test_* database credentials to execute.'
fi
echo 'PENDING: interactive Google sign-in, consent and authenticated oauth_status MCP round trip.'
