#!/usr/bin/env bash
set -Eeuo pipefail
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
[[ $EUID -eq 0 ]] || { echo "STOP: run as root"; exit 1; }
[[ -f var/config/instance.json && -f tests/oauth-dev-complete.patch && -f tests/run_oauth.py ]] || { echo "STOP: required files missing"; exit 1; }
python3 - "$ROOT" <<'PY'
import json,sys,pathlib
from urllib.parse import urlsplit
c=json.load(open('var/config/instance.json'))
assert c.get('environment') == 'dev', 'STOP: environment is not dev'
assert pathlib.Path(c.get('application_root','')).resolve() == pathlib.Path(sys.argv[1]).resolve(), 'STOP: wrong source'
assert urlsplit(c.get('api_url','')).hostname == 'dev.bridge.blacksheep-node-c04fe.com', 'STOP: wrong host'
print('DEV configuration verified')
PY
if git apply --check tests/oauth-dev-complete.patch; then
  git apply tests/oauth-dev-complete.patch
elif git apply --reverse --check tests/oauth-dev-complete.patch; then
  echo "Patch already applied"
else
  echo "STOP: patch incompatible with current installer; no deployment attempted"
  exit 1
fi
bash -n install-bridge.sh
git diff --check
echo "Installer syntax and patch verified. Running DEV installer."
bash install-bridge.sh
python3 tests/run_oauth.py https://dev.bridge.blacksheep-node-c04fe.com | tee /tmp/bridge-oauth-dev-report.txt
