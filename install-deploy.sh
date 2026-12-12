#!/usr/bin/env bash
# One-time bootstrap or explicit worker update. Run over SSH, not through this worker itself.
set -Eeuo pipefail
[[ $EUID -eq 0 ]] || { echo 'Run as root.'; exit 1; }
SOURCE=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
[[ "$SOURCE" == /srv/apps/blacksheep-bridge ]]
[[ $(git -C "$SOURCE" rev-parse --show-toplevel) == "$SOURCE" ]]
[[ -z $(git -C "$SOURCE" status --porcelain) ]] || { echo 'Commit changes before bootstrap.'; exit 1; }
ORIGIN=$(git -C "$SOURCE" remote get-url origin)
case "$ORIGIN" in
 https://github.com/BlackSheep-78/blacksheep-bridge|https://github.com/BlackSheep-78/blacksheep-bridge.git|git@github.com:BlackSheep-78/blacksheep-bridge.git) ;;
 *) echo 'Unexpected repository origin.'; exit 1;;
esac
BRANCH=$(git -C "$SOURCE" symbolic-ref --short HEAD)
GIT_TERMINAL_PROMPT=0 git -c core.hooksPath=/dev/null -C "$SOURCE" ls-remote --exit-code origin "refs/heads/$BRANCH" >/dev/null
python3 - "$SOURCE/services/deploy_manager.py" <<'PY'
import ast,sys
ast.parse(open(sys.argv[1]).read())
PY
install -d -o root -g root -m 0755 "$SOURCE/var" "$SOURCE/var/run"
install -d -o root -g www-data -m 0750 "$SOURCE/var/run/deploy"
install -d -o root -g root -m 0700 "$SOURCE/var/config" "$SOURCE/var/jobs"
python3 - "$SOURCE" "$ORIGIN" "$BRANCH" <<'PY'
import json,sys
from pathlib import Path
p=Path(sys.argv[1])/'var/config/deploy.json'
p.write_text(json.dumps(dict(zip(('repository','origin','branch'),sys.argv[1:]))));p.chmod(0o600)
PY
# The bridge installer validates PHP/templates and configures the public route.
bash "$SOURCE/install-bridge.sh"
install -o root -g root -m 0644 "$SOURCE/deploy/blacksheep-deploy.service" /etc/systemd/system/blacksheep-deploy.service
systemd-analyze verify /etc/systemd/system/blacksheep-deploy.service
systemctl daemon-reload
systemctl enable blacksheep-deploy.service >/dev/null
systemctl restart blacksheep-deploy.service
for attempt in {1..50}; do
 [[ -S "$SOURCE/var/run/deploy/deploy.sock" ]] && break
 sleep 0.1
done
systemctl is-active --quiet blacksheep-deploy.service
[[ -S "$SOURCE/var/run/deploy/deploy.sock" ]]
python3 - "$SOURCE" <<'PY'
import json,socket,sys
from pathlib import Path
p=Path(sys.argv[1]);s=socket.socket(socket.AF_UNIX);s.settimeout(5)
s.connect(str(p/'var/run/deploy/deploy.sock'))
s.sendall(b'{"action":"status","job_id":"00000000000000000000000000000000"}\n')
r=json.loads(s.makefile('rb').readline());s.close()
assert r.get('error')=='Job not found',r
print('PASS: deployment executor responds from new checkout')
PY
echo 'Deployment executor configured for /srv/apps/blacksheep-bridge.'
echo 'Token preserved at /srv/apps/secrets/blacksheep-bridge/token. HTTP prototype remains enabled.'
