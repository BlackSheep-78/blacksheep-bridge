#!/usr/bin/env bash
set -Eeuo pipefail
cd /srv/apps/blacksheep-bridge
python3 - <<'PY'
import json,pathlib
from urllib.parse import urlsplit
p=pathlib.Path('var/config/instance.json')
c=json.loads(p.read_text())
print('environment:',c.get('environment'))
print('application_root:',c.get('application_root'))
u=urlsplit(c.get('api_url',''))
print('api_url_host:',u.hostname)
print('api_url_path:',u.path)
print('schema_version:',c.get('schema_version'))
print('source_match:',pathlib.Path(c.get('application_root','/')).resolve()==pathlib.Path.cwd().resolve())
PY
printf '\nApache active virtual hosts:\n'
apache2ctl -S 2>&1 | grep -E 'dev\.bridge|namevhost|port 80|port 443' | head -35 || true
printf '\nInstaller patch state:\n'
grep -nF 'oauth-protected-resource/mcp.php' install-bridge.sh || true
printf '\nExisting Apache OAuth aliases:\n'
grep -nE 'oauth-(authorization-server|protected-resource)' /etc/apache2/conf-enabled/blacksheep-bridge-*.conf 2>/dev/null || true
