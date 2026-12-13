#!/usr/bin/env bash
# One-time, rerunnable preparation. Run from the live checkout over SSH.
set -Eeuo pipefail
[[ $EUID -eq 0 ]] || { echo 'Run as root.'; exit 1; }
SOURCE=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
[[ "$SOURCE" == /srv/apps/blacksheep-bridge && ! -L "$SOURCE" ]]
[[ -z $(git -C "$SOURCE" status --porcelain) ]] || { echo 'Live checkout is not clean.'; exit 1; }
[[ ! -L /srv/dev && ! -L /srv/secrets && ! -L "$SOURCE/var" ]]
php -l "$SOURCE/public/bridge.php"
php -l "$SOURCE/templates/response.php"
python3 - "$SOURCE" <<'PY'
import ast,sys
from pathlib import Path
for p in (Path(sys.argv[1])/'services').glob('*.py'):ast.parse(p.read_text())
PY
for script in install-bridge.sh install-deploy.sh setup-environments.sh; do bash -n "$SOURCE/$script"; done
install -d -o root -g root -m 0755 /srv/dev "$SOURCE/var/backups"
BACKUP=$(mktemp -d "$SOURCE/var/backups/environments.XXXXXXXX")
chmod 0700 "$BACKUP"
for path in /etc/blacksheep-bridge/paths.env "$SOURCE/var/config/deploy.json" /etc/systemd/system/blacksheep-deploy.service /etc/apache2/conf-available/blacksheep-bridge.conf; do
 [[ ! -f "$path" ]] || cp -a "$path" "$BACKUP/$(basename "$path")"
done
# Clone from local live copies; no network credentials or live file movement needed.
python3 - <<'PY'
import json,re,subprocess
from pathlib import Path
root=Path('/srv/apps');devroot=Path('/srv/dev');pairs=[]
def git(path,*args):
 return subprocess.check_output(['/usr/bin/git','-c','core.hooksPath=/dev/null','-C',str(path),*args],text=True,timeout=60).strip()
# Validate all existing paths before creating any clone.
for live in sorted(root.iterdir()):
 if live.name=='secrets' or live.is_symlink() or not live.is_dir() or not (live/'.git').is_dir():continue
 if not re.fullmatch(r'[a-z0-9][a-z0-9_-]*',live.name):raise SystemExit('Unsupported project name')
 if git(live,'status','--porcelain'):raise SystemExit('Live has uncommitted files: '+str(live))
 origin=git(live,'remote','get-url','origin');branch=git(live,'symbolic-ref','--short','HEAD');dev=devroot/live.name
 if dev.exists() or dev.is_symlink():
  if dev.is_symlink() or not (dev/'.git').is_dir():raise SystemExit('Unexpected dev path: '+str(dev))
  if git(dev,'status','--porcelain'):raise SystemExit('Dev has uncommitted files; preserved: '+str(dev))
  if git(dev,'remote','get-url','origin')!=origin or git(dev,'symbolic-ref','--short','HEAD')!=branch:raise SystemExit('Existing dev origin/branch differs')
 pairs.append((live,dev,origin,branch))
for live,dev,origin,branch in pairs:
 if not dev.exists():
  subprocess.check_call(['/usr/bin/git','-c','core.hooksPath=/dev/null','clone','--no-local','--branch',branch,'--single-branch',str(live),str(dev)])
  git(dev,'remote','set-url','origin',origin)
 print('Prepared: '+str(dev))
PY
# One physical secrets directory; keep the old path as a compatibility link only.
if [[ -L /srv/apps/secrets ]]; then
 [[ $(readlink -f /srv/apps/secrets) == /srv/secrets ]] || { echo 'Unexpected secrets link.'; exit 1; }
elif [[ -d /srv/apps/secrets ]]; then
 [[ ! -e /srv/secrets ]] || { echo 'Both secrets directories exist; stopping without merging.'; exit 1; }
 [[ -s /srv/apps/secrets/blacksheep-bridge/token && ! -L /srv/apps/secrets/blacksheep-bridge/token ]]
 mv /srv/apps/secrets /srv/secrets
elif [[ ! -d /srv/secrets ]]; then
 echo 'No existing secrets directory found.'; exit 1
fi
[[ -s /srv/secrets/blacksheep-bridge/token && ! -L /srv/secrets/blacksheep-bridge/token ]]
[[ -e /srv/apps/secrets ]] || ln -s /srv/secrets /srv/apps/secrets
chown root:www-data /srv/secrets
chmod 0750 /srv/secrets
install -d -o root -g root -m 0755 /etc/blacksheep-bridge
if [[ -e /etc/blacksheep-bridge/paths.env ]]; then
 [[ $(cat /etc/blacksheep-bridge/paths.env) == 'BLACKSHEEP_SECRETS_ROOT=/srv/secrets' ]] || { echo 'Existing paths.env differs; preserved.'; exit 1; }
else
 printf '%s\n' 'BLACKSHEEP_SECRETS_ROOT=/srv/secrets' > /etc/blacksheep-bridge/paths.env
 chmod 0644 /etc/blacksheep-bridge/paths.env
fi
bash "$SOURCE/install-deploy.sh"
echo "SETUP COMPLETE. Configuration backups: $BACKUP"
echo 'Live checkouts and runtime data preserved. One secrets directory; old path is a compatibility link.'
