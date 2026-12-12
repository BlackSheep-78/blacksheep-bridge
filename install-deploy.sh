#!/usr/bin/env bash
# One-time bootstrap. Run from the server Git checkout after pulling these files.
set -Eeuo pipefail
[[ $EUID -eq 0 ]] || { echo 'Run as root.'; exit 1; }
SOURCE=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
[[ -f "$SOURCE/deploy_manager.py" && -f "$SOURCE/blacksheep-deploy.service" ]]
command -v git >/dev/null
command -v python3 >/dev/null
command -v openssl >/dev/null
[[ $(git -C "$SOURCE" rev-parse --show-toplevel) == "$SOURCE" ]]
ORIGIN=$(git -C "$SOURCE" remote get-url origin)
case "$ORIGIN" in
  https://github.com/BlackSheep-78/blacksheep-bridge|https://github.com/BlackSheep-78/blacksheep-bridge.git|git@github.com:BlackSheep-78/blacksheep-bridge.git) ;;
  *) echo 'Unexpected repository origin; refusing deployment setup.'; exit 1;;
esac
BRANCH=$(git -C "$SOURCE" symbolic-ref --short HEAD)
[[ -z $(git -C "$SOURCE" status --porcelain) ]] || { echo 'Commit changes before bootstrap.'; exit 1; }
# GitHub credentials used by this root-run helper must already allow noninteractive fetch.
GIT_TERMINAL_PROMPT=0 git -c core.hooksPath=/dev/null -C "$SOURCE" ls-remote --exit-code origin "refs/heads/$BRANCH" >/dev/null
python3 - "$SOURCE/deploy_manager.py" <<'PY'
import ast,sys
ast.parse(open(sys.argv[1]).read())
PY
install -d -o root -g root -m 0755 /usr/local/lib/blacksheep-deploy
install -d -o root -g www-data -m 0750 /etc/blacksheep-bridge
python3 - "$SOURCE" "$ORIGIN" "$BRANCH" <<'PY'
import json,sys
from pathlib import Path
p=Path('/etc/blacksheep-bridge/deploy.json')
p.write_text(json.dumps(dict(zip(('repository','origin','branch'),sys.argv[1:]))))
p.chmod(0o600)
PY
if [[ ! -e /etc/blacksheep-bridge/deploy-token ]]; then
  openssl rand -hex 32 > /etc/blacksheep-bridge/deploy-token
fi
chown root:www-data /etc/blacksheep-bridge/deploy-token
chmod 0640 /etc/blacksheep-bridge/deploy-token
install -o root -g root -m 0644 "$SOURCE/deploy_manager.py" /usr/local/lib/blacksheep-deploy/deploy_manager.py
install -o root -g root -m 0644 "$SOURCE/blacksheep-deploy.service" /etc/systemd/system/blacksheep-deploy.service
systemd-analyze verify /etc/systemd/system/blacksheep-deploy.service
systemctl daemon-reload
systemctl enable --now blacksheep-deploy.service
systemctl restart blacksheep-deploy.service
systemctl is-active --quiet blacksheep-deploy.service
# Existing installer applies PHP and diagnostic service; it does not restart this worker.
bash "$SOURCE/install-bridge.sh"
echo 'Deployment worker installed. Deployment HTTP requests require HTTPS.'
echo 'Deployment token: /etc/blacksheep-bridge/deploy-token (not printed or emailed).'
echo 'Worker configuration: /etc/blacksheep-bridge/deploy.json'
