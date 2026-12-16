#!/usr/bin/env bash
set -Eeuo pipefail
SOURCE="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
[[ $EUID -eq 0 ]] || { echo "STOP: run as root"; exit 1; }
CONFIG="$SOURCE/var/config/instance.json"
[[ -f "$CONFIG" ]] || { echo "STOP: missing $CONFIG"; exit 1; }
python3 - "$CONFIG" "$SOURCE" <<'PY'
import json,sys,pathlib
c=json.load(open(sys.argv[1]))
assert c.get("environment")=="dev", "STOP: not a DEV instance"
assert pathlib.Path(c.get("application_root","")).resolve()==pathlib.Path(sys.argv[2]).resolve(), "STOP: wrong installation"
assert "dev.bridge.blacksheep-node-c04fe.com" in c.get("api_url",""), "STOP: unexpected API host"
print("DEV instance verified")
PY
test -f "$SOURCE/install-bridge.sh" || { echo "STOP: missing installer"; exit 1; }
test -f "$SOURCE/tests/install-bridge.oauth-dev-ready.sh" || { echo "STOP: missing candidate"; exit 1; }
bash -n "$SOURCE/tests/install-bridge.oauth-dev-ready.sh"
cp -a "$SOURCE/install-bridge.sh" "$SOURCE/install-bridge.sh.pre-oauth-dev"
cp "$SOURCE/tests/install-bridge.oauth-dev-ready.sh" "$SOURCE/install-bridge.sh"
bash -n "$SOURCE/install-bridge.sh"
echo "Running DEV installer; installer has rollback safeguards."
if ! bash "$SOURCE/install-bridge.sh"; then
  cp -a "$SOURCE/install-bridge.sh.pre-oauth-dev" "$SOURCE/install-bridge.sh"
  echo "DEV installer failed; source installer restored. Review installer rollback output."
  exit 1
fi
echo "Running DEV OAuth diagnostics"
python3 "$SOURCE/tests/run_oauth.py" https://dev.bridge.blacksheep-node-c04fe.com | tee /tmp/bridge-oauth-dev-report.txt
