#!/usr/bin/env bash
# Run manually over SSH after committing and pulling this update at the OLD checkout.
set -Eeuo pipefail
[[ $EUID -eq 0 ]] || { echo 'Run as root.'; exit 1; }
OLD=/root/projects/blacksheep-bridge
NEW=/srv/apps/blacksheep-bridge
SOURCE=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
[[ "$SOURCE" == "$OLD" ]] || { echo "Run this from $OLD, before moving the checkout."; exit 1; }
[[ ! -e "$NEW" && ! -L "$NEW" && ! -L /srv/apps && ! -L "$OLD" ]]
[[ $(git -C "$OLD" rev-parse --show-toplevel) == "$OLD" ]]
[[ -z $(git -C "$OLD" status --porcelain) ]] || { echo 'Checkout has uncommitted changes; stopping.'; exit 1; }
for cmd in php python3 git systemctl apache2ctl runuser; do command -v "$cmd" >/dev/null; done
[[ -d /run/systemd/system ]]
php -l "$OLD/public/bridge.php"
php -l "$OLD/templates/response.php"
bash -n "$OLD/install-bridge.sh" "$OLD/install-deploy.sh"
python3 - "$OLD" <<'PY'
import ast,sys
from pathlib import Path
r=Path(sys.argv[1])
for f in ('services/diagnostic_service.py','services/deploy_manager.py'):ast.parse((r/f).read_text())
PY
TOKEN_OLD=/etc/blacksheep-bridge/deploy-token
TOKEN_NEW=/srv/apps/secrets/blacksheep-bridge/token
[[ -s "$TOKEN_OLD" && ! -L "$TOKEN_OLD" ]]
[[ ! -L /srv/apps/secrets && ! -L /srv/apps/secrets/blacksheep-bridge && ! -L "$TOKEN_NEW" ]]
# Stop only when no deployment jobs are active. Never interrupt an installation.
python3 - <<'PY'
import json
from pathlib import Path
for p in Path('/var/lib/blacksheep-deploy').glob('*.json'):
 d=json.loads(p.read_text())
 if d.get('state') in ('queued','running'):raise SystemExit('A deployment is active; wait for it to finish before migration.')
PY
apache2ctl -t
install -d -o root -g root -m 0755 /srv/apps
install -d -o root -g root -m 0711 /srv/apps/secrets
install -d -o root -g www-data -m 0750 /srv/apps/secrets/blacksheep-bridge
if [[ -e "$TOKEN_NEW" ]]; then
 cmp -s "$TOKEN_OLD" "$TOKEN_NEW" || { echo 'Different token already exists at destination; stopping.'; exit 1; }
else
 install -o root -g www-data -m 0640 "$TOKEN_OLD" "$TOKEN_NEW"
fi
install -d -o root -g root -m 0700 "$OLD/var/backups"
BACKUP=$(mktemp -d "$OLD/var/backups/migration.XXXXXXXX")
chmod 0700 "$BACKUP"
for pair in 'apache:/etc/apache2/conf-available/blacksheep-bridge.conf' 'diagnostic:/etc/systemd/system/blacksheep-bridge.service' 'worker:/etc/systemd/system/blacksheep-deploy.service'; do
 name=${pair%%:*}; file=${pair#*:}
 [[ -f "$file" && ! -L "$file" ]] || { echo "Missing old system configuration: $file"; exit 1; }
 cp -a "$file" "$BACKUP/$name"
done
# Capture service state for rollback.
DIAG_ACTIVE=0; WORKER_ACTIVE=0
systemctl is-active --quiet blacksheep-bridge.service && DIAG_ACTIVE=1
systemctl is-active --quiet blacksheep-deploy.service && WORKER_ACTIVE=1
MOVED=0
rollback() {
 code=$?; trap - ERR; set +e
 systemctl stop blacksheep-deploy.service blacksheep-bridge.service
 if (( MOVED )); then CURRENT="$NEW"; else CURRENT="$OLD"; fi
 saved="$CURRENT/var/backups/$(basename "$BACKUP")"
 cp -a "$saved/apache" /etc/apache2/conf-available/blacksheep-bridge.conf
 cp -a "$saved/diagnostic" /etc/systemd/system/blacksheep-bridge.service
 cp -a "$saved/worker" /etc/systemd/system/blacksheep-deploy.service
 if (( MOVED )); then mv "$NEW" "$OLD"; fi
 systemctl daemon-reload
 (( ! DIAG_ACTIVE )) || systemctl start blacksheep-bridge.service
 (( ! WORKER_ACTIVE )) || systemctl start blacksheep-deploy.service
 apache2ctl -t && systemctl reload apache2
 echo "Migration failed. Previous paths/configuration restored where possible. Inspect $OLD/var/backups before retrying."
 exit "$code"
}
trap rollback ERR
systemctl stop blacksheep-deploy.service blacksheep-bridge.service
mv "$OLD" "$NEW"
MOVED=1
cd "$NEW"
BACKUP="$NEW/var/backups/$(basename "$BACKUP")"
chmod 0755 "$NEW"
# Retain historical job records inside the application instead of /var/lib.
install -d -o root -g root -m 0700 "$NEW/var/jobs"
if [[ -d /var/lib/blacksheep-deploy && ! -L /var/lib/blacksheep-deploy ]]; then
 cp -a /var/lib/blacksheep-deploy/. "$NEW/var/jobs/"
fi
# Protect tracked code from runtime users; only local var subfolders are writable by services.
python3 - "$NEW" <<'PY'
import os,subprocess,sys
from pathlib import Path
r=Path(sys.argv[1]);files=subprocess.check_output(['git','-C',str(r),'ls-files','-z']).split(b'\0')
for item in files:
 if not item:continue
 p=r/os.fsdecode(item)
 if p.is_symlink():raise SystemExit('Tracked symlink requires review: '+str(p))
 if p.is_file():os.chown(p,0,0);os.chmod(p,p.stat().st_mode & ~0o022)
 for parent in p.parents:
  if parent==r.parent:break
  os.chown(parent,0,0);os.chmod(parent,0o755)
PY
bash "$NEW/install-deploy.sh"
# Compare without printing the secret.
cmp -s "$TOKEN_OLD" "$TOKEN_NEW"
trap - ERR
# Keep obsolete live copies only as protected rollback archives, never active app source.
# Retire only recognized files; unexpected contents are left for explicit inspection.
python3 - "$BACKUP" <<'PY'
import shutil,sys
from pathlib import Path
backup=Path(sys.argv[1])/'retired';backup.mkdir(mode=0o700)
checks=[('/var/www/projects/blacksheep-systems/openai/bridge.php','Echo-only prototype'),
        ('/opt/blacksheep-bridge/diagnostic_service.py','diagnostic'),
        ('/opt/blacksheep-bridge/echo_service.py','diagnostic'),
        ('/usr/local/lib/blacksheep-deploy/deploy_manager.py','deployment')]
for name,marker in checks:
 p=Path(name)
 if p.is_file() and not p.is_symlink():
  if marker.lower() in p.read_text().lower():
   dest=backup/p.name
   if dest.exists():dest=backup/(p.parent.name+'-'+p.name)
   shutil.move(str(p),str(dest))
  else:print('Left unrecognized old file for review: '+name)
for name in ('/etc/blacksheep-bridge','/var/lib/blacksheep-deploy'):
 p=Path(name)
 if p.is_dir() and not p.is_symlink():shutil.move(str(p),str(backup/p.name))
PY
echo 'MIGRATION COMPLETE. Checkout and runtime: /srv/apps/blacksheep-bridge'
echo 'Existing shared token preserved: /srv/apps/secrets/blacksheep-bridge/token'
echo "Protected rollback archive: $BACKUP"
echo 'Return to the new directory with: cd /srv/apps/blacksheep-bridge'
