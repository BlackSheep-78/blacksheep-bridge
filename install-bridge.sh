#!/usr/bin/env bash
# Configure this installation using its local instance configuration.
set -Eeuo pipefail
printf '%s\n' 'BRIDGE_TRACE {"file":"install-bridge.sh","step":"installer_started","ok":true}'
[[ $EUID -eq 0 ]] || { echo 'Run on the server as root.'; exit 1; }
SOURCE=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
[[ "$SOURCE" =~ ^/[a-zA-Z0-9_/-]+$ ]]
CONFIG="$SOURCE/var/config/instance.json"
[[ -f "$CONFIG" && ! -L "$CONFIG" ]] || { echo 'Bootstrap this installation first.'; exit 1; }
CONFIG_VALUES=$(python3 - "$CONFIG" "$SOURCE" <<'PYCONFIG'
import json,re,sys
from pathlib import Path
from urllib.parse import urlsplit
config=json.loads(Path(sys.argv[1]).read_text());source=Path(sys.argv[2])
if config.get('schema_version')!=4 or Path(config['application_root']).resolve()!=source:raise SystemExit('Configuration does not belong to this installation')
environment=config['environment'];url=urlsplit(config['api_url'])
if not re.fullmatch(r'[a-z][a-z0-9-]*',environment) or url.scheme not in ('http','https') or not url.hostname or url.port not in (None,80,443) or url.username or url.password or url.query or url.fragment or not re.fullmatch(r'[a-zA-Z0-9.-]+',url.hostname) or not re.fullmatch(r'/[a-zA-Z0-9/_-]*',url.path or '/'):
 raise SystemExit('Invalid instance configuration')
print(environment);print(url.path or '/');print(url.hostname);print(config['secrets_root']);print(url.scheme)
PYCONFIG
)
mapfile -t INSTANCE_VALUES <<< "$CONFIG_VALUES"
ENVIRONMENT=${INSTANCE_VALUES[0]}
API_PATH=${INSTANCE_VALUES[1]}
API_HOST=${INSTANCE_VALUES[2]}
SECRETS_ROOT=${INSTANCE_VALUES[3]}
API_SCHEME=${INSTANCE_VALUES[4]}
TLS_HELPER="$SOURCE/configure-dev-tls.py"
if [[ "$API_SCHEME" == https ]]; then
 [[ "$ENVIRONMENT" == dev && "$API_PATH" == / && "$API_HOST" == dev.bridge.blacksheep-node-c04fe.com ]] || { echo 'HTTPS integration requires the exact DEV root endpoint.'; exit 1; }
 [[ -f "$TLS_HELPER" && ! -L "$TLS_HELPER" ]] || { echo 'Missing TLS integration helper.'; exit 1; }
 python3 "$TLS_HELPER" --mode check --host "$API_HOST" --source "$SOURCE" --secrets "$SECRETS_ROOT" --backup "$SOURCE/var/backups"
fi
SERVICE="blacksheep-bridge-$ENVIRONMENT"
for f in public/index.php public/mcp.php public/oauth-authorize.php public/oauth-token.php public/oauth-metadata.php public/oauth-protected-resource-metadata.php lib/oauth_store.php lib/oauth_pkce.php lib/oauth_guard.php lib/bridge_core.php lib/tools_manifest.php tools.manifest.json tools.manifest.schema.json templates/response.php services/diagnostic_service.py services/file_access.py deploy/blacksheep-bridge.service; do
  [[ -f "$SOURCE/$f" && ! -L "$SOURCE/$f" ]] || { echo "Missing or unexpected file: $f"; exit 1; }
done
[[ ! -L "$SOURCE/var" ]]
[[ "$SECRETS_ROOT" =~ ^/[a-zA-Z0-9_/-]+$ && ! -L "$SECRETS_ROOT" && ! -L "$SECRETS_ROOT/blacksheep-bridge" ]]
export BLACKSHEEP_SECRETS_ROOT="$SECRETS_ROOT"
php -l "$SOURCE/public/index.php"
php -l "$SOURCE/public/mcp.php"
for f in public/oauth-authorize.php public/oauth-token.php public/oauth-metadata.php public/oauth-protected-resource-metadata.php lib/oauth_store.php lib/oauth_pkce.php lib/oauth_guard.php; do php -l "$SOURCE/$f"; done
php -l "$SOURCE/lib/bridge_core.php"
php -l "$SOURCE/lib/tools_manifest.php"
php -r 'require $argv[1]."/lib/tools_manifest.php"; bridge_manifest_projects($argv[1]);' "$SOURCE"
php -l "$SOURCE/templates/response.php"
python3 - "$SOURCE/services/diagnostic_service.py" <<'PY'
import ast,sys
ast.parse(open(sys.argv[1]).read())
PY
TOKEN="$SECRETS_ROOT/blacksheep-bridge/token"
[[ -s "$TOKEN" && ! -L "$TOKEN" ]] || { echo 'Existing shared token must be migrated first.'; exit 1; }
if ! id blacksheep-bridge >/dev/null 2>&1; then
 useradd --system --no-create-home --home-dir /nonexistent --shell /usr/sbin/nologin --gid www-data blacksheep-bridge
fi
install -d -o root -g root -m 0755 "$SOURCE/var" "$SOURCE/var/run" "$SOURCE/var/backups"
install -d -o blacksheep-bridge -g www-data -m 0750 "$SOURCE/var/run/diagnostic"
chmod 0755 "$(dirname "$SOURCE")" "$SOURCE" "$SOURCE/public" "$SOURCE/templates" "$SOURCE/services"
chown root:www-data "$SECRETS_ROOT/blacksheep-bridge" "$TOKEN"
chmod 0750 "$SECRETS_ROOT/blacksheep-bridge"
chmod 0640 "$TOKEN"
CONF="/etc/apache2/conf-available/$SERVICE.conf"
UNIT="/etc/systemd/system/$SERVICE.service"
[[ ! -L "$CONF" && ! -L "$UNIT" ]]
if [[ -f "$CONF" ]]; then
 [[ $(cat "$CONF") == *'Managed by blacksheep-bridge/'* ]] || { echo 'Unrecognized Apache config; stopping.'; exit 1; }
fi
BACKUP=$(mktemp -d "$SOURCE/var/backups/install.XXXXXXXX")
chmod 0700 "$BACKUP"
[[ ! -f "$CONF" ]] || cp -a "$CONF" "$BACKUP/apache.conf"
[[ ! -f "$UNIT" ]] || cp -a "$UNIT" "$BACKUP/diagnostic.service"
rollback() {
 code=$?; trap - ERR; set +e
 if [[ "$API_SCHEME" == https ]]; then
  python3 "$TLS_HELPER" --mode restore --host "$API_HOST" --source "$SOURCE" --secrets "$SECRETS_ROOT" --backup "$BACKUP"
 fi
 if [[ -f "$BACKUP/apache.conf" ]]; then cp -a "$BACKUP/apache.conf" "$CONF"; else a2disconf "$SERVICE" >/dev/null; rm -f "$CONF"; fi
 if [[ -f "$BACKUP/diagnostic.service" ]]; then cp -a "$BACKUP/diagnostic.service" "$UNIT"; else rm -f "$UNIT"; fi
 systemctl daemon-reload
 systemctl restart "$SERVICE.service"
 apache2ctl -t && systemctl reload apache2
 echo "Setup failed; previous system configuration restored. Backup: $BACKUP"
 exit "$code"
}
trap rollback ERR
sed "s|@ROOT@|$SOURCE|g" "$SOURCE/deploy/blacksheep-bridge.service" > "$UNIT"
chmod 0644 "$UNIT"
if [[ "$API_PATH" == / ]]; then
cat > "$CONF" <<APACHE
# Managed by blacksheep-bridge/install-bridge.sh. Instance virtual host.
<VirtualHost *:80>
    ServerName $API_HOST
    DocumentRoot "$SOURCE/public"
    DirectoryIndex index.php
    Alias "/mcp" "$SOURCE/public/mcp.php"
    Alias "/oauth/authorize" "$SOURCE/public/oauth-authorize.php"
    Alias "/oauth/token" "$SOURCE/public/oauth-token.php"
    Alias "/.well-known/oauth-authorization-server" "$SOURCE/public/oauth-metadata.php"
    Alias "/.well-known/oauth-protected-resource" "$SOURCE/public/oauth-protected-resource-metadata.php"
    <Directory "$SOURCE/public">
        SetEnv BLACKSHEEP_SECRETS_ROOT "$SECRETS_ROOT"
        Require all granted
        Options -Indexes
        AllowOverride None
    </Directory>
</VirtualHost>
APACHE
else
cat > "$CONF" <<APACHE
# Managed by blacksheep-bridge/install-bridge.sh. Only the API entry point is public.
AliasMatch "^$API_PATH$" "$SOURCE/public/index.php"
AliasMatch "^${API_PATH%/}/mcp$" "$SOURCE/public/mcp.php"
AliasMatch "^${API_PATH%/}/oauth/authorize$" "$SOURCE/public/oauth-authorize.php"
AliasMatch "^${API_PATH%/}/oauth/token$" "$SOURCE/public/oauth-token.php"
AliasMatch "^${API_PATH%/}/.well-known/oauth-authorization-server$" "$SOURCE/public/oauth-metadata.php"
AliasMatch "^${API_PATH%/}/.well-known/oauth-protected-resource$" "$SOURCE/public/oauth-protected-resource-metadata.php"
<Directory "$SOURCE/public">
    SetEnv BLACKSHEEP_SECRETS_ROOT "$SECRETS_ROOT"
    Require all granted
    Options -Indexes
    AllowOverride None
</Directory>
APACHE
fi
chmod 0644 "$CONF"
if systemctl cat blacksheep-bridge.service 2>/dev/null | grep -Fq "$SOURCE/services/diagnostic_service.py"; then
 systemctl disable --now blacksheep-bridge.service
fi
LEGACY_CONF=/etc/apache2/conf-available/blacksheep-bridge.conf
if [[ "$CONF" != "$LEGACY_CONF" && -f "$LEGACY_CONF" ]] && grep -Fq "$SOURCE/public/" "$LEGACY_CONF"; then
 a2disconf blacksheep-bridge >/dev/null
fi
systemd-analyze verify "$UNIT"
systemctl daemon-reload
systemctl restart "$SERVICE.service"
systemctl enable "$SERVICE.service" >/dev/null
for attempt in {1..50}; do
 [[ -S "$SOURCE/var/run/diagnostic/bridge.sock" ]] && break
 sleep 0.1
done
systemctl is-active --quiet "$SERVICE.service"
[[ -S "$SOURCE/var/run/diagnostic/bridge.sock" ]]
a2enconf "$SERVICE" >/dev/null
if [[ "$API_SCHEME" == https ]]; then
 python3 "$TLS_HELPER" --mode apply --host "$API_HOST" --source "$SOURCE" --secrets "$SECRETS_ROOT" --backup "$BACKUP"
fi
apache2ctl -t
systemctl reload apache2
BRIDGE_API_PATH="$API_PATH" BRIDGE_API_HOST="$API_HOST" python3 - <<'PY'
import json,urllib.request,urllib.error,os
from pathlib import Path
base='http://127.0.0.1'+os.environ['BRIDGE_API_PATH']
token=(Path(os.environ['BLACKSHEEP_SECRETS_ROOT'])/'blacksheep-bridge/token').read_text().strip()
opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
def call(suffix='',data=None,key=None):
 h={'Host':os.environ['BRIDGE_API_HOST']}
 if data is not None:h['Content-Type']='application/json'
 if key is not None:h['X-Bridge-Token']=key
 q=urllib.request.Request(base+suffix,data=None if data is None else json.dumps(data).encode(),headers=h)
 try:
  with opener.open(q,timeout=10) as r:return r.status,r.headers.get_content_type(),r.read().decode()
 except urllib.error.HTTPError as e:return e.code,e.headers.get_content_type(),e.read().decode()
def require_json(status,kind,text,context):
 if not text.strip():
  raise RuntimeError(f'{context}: empty HTTP response (status={status}, content-type={kind}); check Apache vhost routing and error log')
 if kind!='application/json':
  raise RuntimeError(f'{context}: expected JSON, got HTTP {status}, content-type={kind}, body={text[:300]!r}')
 try:
  return json.loads(text)
 except json.JSONDecodeError as exc:
  raise RuntimeError(f'{context}: invalid JSON, HTTP {status}, body={text[:300]!r}') from exc
status,kind,text=call();d=require_json(status,kind,text,'Bridge discovery')
assert status==200 and kind=='application/json' and d['api']=='Blacksheep Bridge',d
management=next(item for item in d['requests'] if item.get('header')=='X-Bridge-Deploy-Token')
assert all(a in management['actions'] for a in ['pull','install','status','projects']),d
assert token not in text,'Discovery exposed credential'
status,kind,text=call('?view=html')
assert status==200 and kind=='text/html' and '<h1>Bridge diagnostics</h1>' in text
assert token not in text,'HTML exposed credential'
for suffix in ('?test=php','?test=chain','?test=status'):
 status,kind,text=call(suffix);assert status==200 and require_json(status,kind,text,'Bridge diagnostic/authentication')['ok'] is True,text
status,kind,text=call('?view=html&test=php')
assert status==200 and kind=='text/html' and 'blacksheep-bridge-php' in text
for key in (None,token+'-wrong'):
 status,kind,text=call(data={'operation':'echo','message':'Installer authentication check'},key=key);assert status==401,text
status,kind,text=call(data={'operation':'echo','message':'Installer authentication check'},key=token)
assert status==200 and require_json(status,kind,text,'Bridge diagnostic/authentication')['ok'] is True,text
print('PASS: JSON discovery, external HTML template, diagnostics and shared-token authentication')
PY
trap - ERR
echo "Bridge runs directly from $SOURCE at $API_SCHEME://$API_HOST$API_PATH."
echo "System configuration backup: $BACKUP"
