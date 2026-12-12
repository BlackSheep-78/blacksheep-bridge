#!/usr/bin/env bash
# Ubuntu installer for echo and authenticated fixed diagnostic commands.
set -Eeuo pipefail
[[ $EUID -eq 0 ]] || { echo 'Run this script as root on the Ubuntu server.'; exit 1; }
SOURCE=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
WEBROOT=/var/www/projects/blacksheep-systems
APP=/opt/blacksheep-bridge
UNIT=/etc/systemd/system/blacksheep-bridge.service
DEST="$WEBROOT/openai/bridge.php"
LEGACY="$WEBROOT/bridge/bridge.php"
CONF=/etc/apache2/conf-available/blacksheep-bridge.conf
ENABLED=/etc/apache2/conf-enabled/blacksheep-bridge.conf
for f in bridge.php diagnostic_service.py blacksheep-bridge.service; do
  [[ -f "$SOURCE/$f" ]] || { echo "Missing source file: $f"; exit 1; }
done
[[ -d "$WEBROOT" && ! -L "$WEBROOT/bridge" && ! -L "$WEBROOT/openai" && ! -L "$DEST" && ! -L "$LEGACY" && ! -L "$CONF" ]] || { echo 'Unexpected web directory or symlink; stopping.'; exit 1; }
if [[ -f "$LEGACY" ]]; then
  python3 - "$LEGACY" <<'CHECK'
from pathlib import Path
import sys
text=Path(sys.argv[1]).read_text()
if 'unix:///run/blacksheep-bridge/bridge.sock' not in text or 'Echo-only prototype' not in text:
    raise SystemExit('Old bridge file is not recognized; refusing to remove it.')
CHECK
fi
[[ -d /run/systemd/system ]] || { echo 'This installer requires systemd.'; exit 1; }
packages=()
command -v python3 >/dev/null || packages+=(python3)
command -v php >/dev/null || packages+=(php-cli)
command -v curl >/dev/null || packages+=(curl)
if (( ${#packages[@]} )); then
  apt-get update
  DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends "${packages[@]}"
fi
# Refuse to overwrite unrelated files at the new managed locations.
python3 - "$DEST" "$CONF" <<'CHECK'
from pathlib import Path
import sys
for name,marker in ((sys.argv[1], 'Echo-only prototype'), (sys.argv[2], 'Managed by blacksheep-bridge/install-bridge.sh')):
    p=Path(name)
    if p.exists() and (not p.is_file() or not any(m in p.read_text() for m in (marker, marker.replace('install-bridge.sh', 'install.sh')))):
        raise SystemExit('Unrecognized file at managed destination: ' + name)
CHECK
getent group www-data >/dev/null
id www-data >/dev/null
php -l "$SOURCE/bridge.php"
python3 - "$SOURCE/diagnostic_service.py" <<'PY'
import ast,sys
ast.parse(open(sys.argv[1]).read())
if sys.version_info < (3,8): raise SystemExit('Python 3.8 or later required')
PY
apache2ctl -t
BACKUP=$(mktemp -d /var/backups/blacksheep-bridge.XXXXXXXX)
chmod 0700 "$BACKUP"
[[ ! -e "$DEST" ]] || cp -a "$DEST" "$BACKUP/bridge.php"
[[ ! -e "$APP/diagnostic_service.py" ]] || cp -a "$APP/diagnostic_service.py" "$BACKUP/diagnostic_service.py"
[[ ! -e "$UNIT" ]] || cp -a "$UNIT" "$BACKUP/blacksheep-bridge.service"
[[ ! -e "$CONF" ]] || cp -a "$CONF" "$BACKUP/apache.conf"
[[ ! -e "$LEGACY" ]] || cp -a "$LEGACY" "$BACKUP/legacy-bridge.php"
conf_enabled=0
[[ ! -e "$ENABLED" && ! -L "$ENABLED" ]] || conf_enabled=1
token_created=0
legacy_removed=0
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
    if [[ -f "$BACKUP/apache.conf" ]]; then cp -a "$BACKUP/apache.conf" "$CONF"; else rm -f "$CONF"; fi
    if (( ! conf_enabled )); then a2disconf blacksheep-bridge >/dev/null; fi
    if (( legacy_removed )); then
      install -d -m 0755 "$WEBROOT/bridge"
      cp -a "$BACKUP/legacy-bridge.php" "$LEGACY"
    fi
    if apache2ctl -t; then systemctl reload apache2; fi
    if (( token_created )); then rm -f /etc/blacksheep-bridge/deploy-token; rmdir /etc/blacksheep-bridge 2>/dev/null || true; fi
    systemctl stop blacksheep-bridge.service
    if [[ -f "$BACKUP/diagnostic_service.py" ]]; then cp -a "$BACKUP/diagnostic_service.py" "$APP/diagnostic_service.py"; else rm -f "$APP/diagnostic_service.py"; fi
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
[[ ! -L /etc/blacksheep-bridge && ! -L /etc/blacksheep-bridge/deploy-token ]]
install -d -o root -g www-data -m 0750 /etc/blacksheep-bridge
if [[ ! -e /etc/blacksheep-bridge/deploy-token ]]; then
  token_created=1
  python3 -c 'import secrets; print(secrets.token_hex(32))' > /etc/blacksheep-bridge/deploy-token
fi
chown root:www-data /etc/blacksheep-bridge/deploy-token
chmod 0640 /etc/blacksheep-bridge/deploy-token
install -d -o root -g root -m 0755 "$APP"
install -o root -g root -m 0644 "$SOURCE/diagnostic_service.py" "$APP/diagnostic_service.py"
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
install -d -o root -g root -m 0755 "$WEBROOT/openai"
install -o root -g root -m 0644 "$SOURCE/bridge.php" "$DEST"
cat > "$CONF" <<'APACHE'
# Managed by blacksheep-bridge/install-bridge.sh. One public route, one PHP file.
AliasMatch "^/openai/bridge$" "/var/www/projects/blacksheep-systems/openai/bridge.php"
<Directory "/var/www/projects/blacksheep-systems/openai">
    Require all granted
    Options -Indexes
</Directory>
APACHE
chmod 0644 "$CONF"
a2enconf blacksheep-bridge >/dev/null
apache2ctl -t
systemctl reload apache2
curl --fail --silent --show-error --max-time 10 --noproxy '*' \
  -H 'Host: blacksheep-node-c04fe.com' -H 'Content-Type: application/json' \
  -H "X-Bridge-Token: $(cat /etc/blacksheep-bridge/deploy-token)" \
  --data '{"message":"HTTP installation test"}' \
  http://127.0.0.1/openai/bridge > "$BACKUP/http-response.json"
python3 - "$BACKUP/http-response.json" <<'PY'
import json,sys
with open(sys.argv[1]) as f: r=json.load(f)
assert r.get('ok') is True and r.get('service')=='blacksheep-bridge-python' and r.get('message')=='HTTP installation test',r
print('PASS: Apache -> PHP -> Python -> JSON response')
PY
curl --fail --silent --show-error --max-time 10 --noproxy '*' \
  -H 'Host: blacksheep-node-c04fe.com' \
  http://127.0.0.1/openai/bridge > "$BACKUP/menu.html"
curl --fail --silent --show-error --max-time 10 --noproxy '*' \
  -H 'Host: blacksheep-node-c04fe.com' \
  'http://127.0.0.1/openai/bridge?test=php' > "$BACKUP/php.json"
curl --fail --silent --show-error --max-time 10 --noproxy '*' \
  -H 'Host: blacksheep-node-c04fe.com' \
  'http://127.0.0.1/openai/bridge?test=chain' > "$BACKUP/chain.json"
python3 - "$BACKUP" <<'CHECK'
from pathlib import Path
import json,sys
p=Path(sys.argv[1])
menu=(p/'menu.html').read_text()
assert '<h1>Bridge diagnostics</h1>' in menu and 'await fetch(' in menu, 'Menu missing'
r=json.loads((p/'php.json').read_text())
assert r.get('ok') is True and r.get('service')=='blacksheep-bridge-php',r
r=json.loads((p/'chain.json').read_text())
assert r.get('ok') is True and r.get('service')=='blacksheep-bridge-python',r
assert r['trace'][-1]['step']=='python_echo_verified',r
print('PASS: clean route, menu, PHP test and full Python diagnostic trace')
CHECK
python3 - <<'AUTH'
import json,urllib.request,urllib.error
from pathlib import Path
url='http://127.0.0.1/openai/bridge'
token=Path('/etc/blacksheep-bridge/deploy-token').read_text().strip()
def post(value):
    headers={'Host':'blacksheep-node-c04fe.com','Content-Type':'application/json'}
    if value is not None: headers['X-Bridge-Token']=value
    req=urllib.request.Request(url,data=json.dumps({'operation':'command','command':'whoami'}).encode(),headers=headers)
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(req,timeout=10) as r: return r.status,json.load(r)
    except urllib.error.HTTPError as e: return e.code,json.load(e)
for value in (None, token+'-wrong'):
    status,data=post(value)
    assert status==401 and not data['ok'],(status,data)
status,data=post(token)
assert status==200 and data['ok'] and data['exit_code']==0,data
assert data['stdout'].strip()=='blacksheep-bridge',data
assert any(s['step']=='token_validated' for s in data['trace']),data
print('PASS: missing/wrong tokens rejected; correct token executes whoami as service user')
AUTH
systemctl enable blacksheep-bridge.service
# Remove only the recognized legacy file after all new-route checks pass.
if [[ -f "$LEGACY" ]]; then
  legacy_removed=1
  rm -- "$LEGACY"
  rmdir -- "$WEBROOT/bridge" 2>/dev/null || true
fi
trap - ERR
echo "Echo bridge installed and enabled at boot. Backups: $BACKUP"
echo 'Fixed diagnostic commands only. POST token enabled. HTTPS is not installed.'

# Both diagnostic and deployment requests now use the same credential.
rm -f /etc/blacksheep-bridge/token
