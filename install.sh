#!/usr/bin/env bash
# Ubuntu installer for the echo-only prototype. No remote command execution.
set -Eeuo pipefail
[[ $EUID -eq 0 ]] || { echo 'Run this script as root on the Ubuntu server.'; exit 1; }
SOURCE=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
WEBROOT=/var/www/projects/blacksheep-systems
APP=/opt/blacksheep-bridge
UNIT=/etc/systemd/system/blacksheep-bridge.service
DEST="$WEBROOT/bridge/bridge.php"
for f in bridge.php echo_service.py blacksheep-bridge.service; do
  [[ -f "$SOURCE/$f" ]] || { echo "Missing source file: $f"; exit 1; }
done
[[ -d "$WEBROOT" && ! -L "$WEBROOT/bridge" && ! -L "$DEST" ]] || { echo 'Unexpected web directory or symlink; stopping.'; exit 1; }
[[ -d /run/systemd/system ]] || { echo 'This installer requires systemd.'; exit 1; }
packages=()
command -v python3 >/dev/null || packages+=(python3)
command -v php >/dev/null || packages+=(php-cli)
command -v curl >/dev/null || packages+=(curl)
if (( ${#packages[@]} )); then
  apt-get update
  DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends "${packages[@]}"
fi
getent group www-data >/dev/null
id www-data >/dev/null
php -l "$SOURCE/bridge.php"
python3 - "$SOURCE/echo_service.py" <<'PY'
import ast,sys
ast.parse(open(sys.argv[1]).read())
if sys.version_info < (3,8): raise SystemExit('Python 3.8 or later required')
PY
apache2ctl -t
BACKUP=$(mktemp -d /var/backups/blacksheep-bridge.XXXXXXXX)
chmod 0700 "$BACKUP"
[[ ! -e "$DEST" ]] || cp -a "$DEST" "$BACKUP/bridge.php"
[[ ! -e "$APP/echo_service.py" ]] || cp -a "$APP/echo_service.py" "$BACKUP/echo_service.py"
[[ ! -e "$UNIT" ]] || cp -a "$UNIT" "$BACKUP/blacksheep-bridge.service"
was_active=0; was_enabled=0
systemctl is-active --quiet blacksheep-bridge.service && was_active=1
systemctl is-enabled --quiet blacksheep-bridge.service && was_enabled=1
changed=0
rollback() {
  code=$?
  trap - ERR
  set +e
  if (( changed )); then
    if [[ -f "$BACKUP/bridge.php" ]]; then cp -a "$BACKUP/bridge.php" "$DEST"; else rm -f "$DEST"; fi
    systemctl stop blacksheep-bridge.service
    if [[ -f "$BACKUP/echo_service.py" ]]; then cp -a "$BACKUP/echo_service.py" "$APP/echo_service.py"; else rm -f "$APP/echo_service.py"; fi
    if [[ -f "$BACKUP/blacksheep-bridge.service" ]]; then cp -a "$BACKUP/blacksheep-bridge.service" "$UNIT"; else rm -f "$UNIT"; fi
    systemctl daemon-reload
    if (( was_active )); then systemctl start blacksheep-bridge.service; fi
    if (( ! was_enabled )); then systemctl disable blacksheep-bridge.service 2>/dev/null; fi
  fi
  echo "Installation failed. Previous application files restored where applicable. Backups: $BACKUP"
  echo 'Installed dependency packages and a newly created service account are retained.'
  exit "$code"
}
trap rollback ERR
if ! id blacksheep-bridge >/dev/null 2>&1; then
  useradd --system --no-create-home --home-dir /nonexistent --shell /usr/sbin/nologin --gid www-data blacksheep-bridge
fi
changed=1
install -d -o root -g root -m 0755 "$APP"
install -o root -g root -m 0644 "$SOURCE/echo_service.py" "$APP/echo_service.py"
install -o root -g root -m 0644 "$SOURCE/blacksheep-bridge.service" "$UNIT"
systemd-analyze verify "$UNIT"
systemctl daemon-reload
systemctl restart blacksheep-bridge.service
ready=0
for attempt in {1..50}; do
  if [[ -S /run/blacksheep-bridge/bridge.sock ]]; then ready=1; break; fi
  sleep 0.1
done
[[ $ready -eq 1 ]]
systemctl is-active --quiet blacksheep-bridge.service
runuser -u www-data -- python3 - <<'PY'
import socket,json
with socket.socket(socket.AF_UNIX) as s:
    s.settimeout(5)
    s.connect('/run/blacksheep-bridge/bridge.sock')
    s.sendall(b'{"operation":"echo","message":"Socket installation test"}\n')
    reply=json.loads(s.makefile('rb').readline(16384))
    assert reply.get('ok') is True and reply.get('message')=='Socket installation test',reply
print('PASS: Python service reachable as Apache user')
PY
install -d -o root -g root -m 0755 "$WEBROOT/bridge"
install -o root -g root -m 0644 "$SOURCE/bridge.php" "$DEST"
curl --fail --silent --show-error --max-time 10 --noproxy '*' \
  -H 'Host: blacksheep-node-c04fe.com' -H 'Content-Type: application/json' \
  --data '{"message":"HTTP installation test"}' \
  http://127.0.0.1/bridge/bridge.php > "$BACKUP/http-response.json"
python3 - "$BACKUP/http-response.json" <<'PY'
import json,sys
with open(sys.argv[1]) as f: r=json.load(f)
assert r.get('ok') is True and r.get('service')=='blacksheep-bridge-python' and r.get('message')=='HTTP installation test',r
print('PASS: Apache -> PHP -> Python -> JSON response')
PY
systemctl enable blacksheep-bridge.service
trap - ERR
echo "Echo bridge installed and enabled at boot. Backups: $BACKUP"
echo 'Echo only. HTTPS, authentication and command execution are not installed.'
