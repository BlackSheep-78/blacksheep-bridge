#!/usr/bin/env bash
# Bootstrap one independent installation. Run manually through SSH.
set -Eeuo pipefail
[[ $EUID -eq 0 ]] || { echo 'Run as root.'; exit 1; }
SOURCE=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
[[ ! -L "$SOURCE/var" ]]
ENVIRONMENT= API_URL= PROFILE=
while (($#)); do
 case "$1" in
  --environment) ENVIRONMENT=${2:?}; shift 2 ;;
  --url) API_URL=${2:?}; shift 2 ;;
  --profile) PROFILE=${2:?}; shift 2 ;;
  *) echo "Unknown argument: $1"; exit 1 ;;
 esac
done
[[ "$PROFILE" == authoring || "$PROFILE" == deployment ]] || { echo "Supply --profile authoring or deployment"; exit 1; }
[[ "$ENVIRONMENT" =~ ^[a-z][a-z0-9-]*$ && -n "$API_URL" ]] || { echo 'Supply --environment NAME --url https://HOST/PATH'; exit 1; }
[[ ! -f /etc/blacksheep-bridge/paths.env ]] || source /etc/blacksheep-bridge/paths.env
export BLACKSHEEP_SECRETS_ROOT=${BLACKSHEEP_SECRETS_ROOT:-/srv/secrets}
install -d -o root -g root -m 0755 "$SOURCE/var" "$SOURCE/var/run"
install -d -o root -g www-data -m 0750 "$SOURCE/var/config" "$SOURCE/var/run/deploy"
install -d -o root -g root -m 0700 "$SOURCE/var/jobs" "$SOURCE/var/backups"
PYTHONDONTWRITEBYTECODE=1 python3 - "$SOURCE" "$ENVIRONMENT" "$API_URL" "$PROFILE" <<'PY'
import json,os,re,subprocess,sys
from pathlib import Path
from urllib.parse import urlsplit
source=Path(sys.argv[1]);environment=sys.argv[2];url=sys.argv[3];profile=sys.argv[4];parsed=urlsplit(url)
import sys as _sys
_sys.path.insert(0,str(source/'services'))
from deploy_manager import AUTHORING_ACTIONS,DEPLOYMENT_ACTIONS
permissions=list(AUTHORING_ACTIONS if profile=='authoring' else DEPLOYMENT_ACTIONS)
if parsed.scheme not in ('http','https') or not parsed.hostname or parsed.port not in (None,80,443) or parsed.username or parsed.password or parsed.query or parsed.fragment:
 raise SystemExit('Use an HTTP or HTTPS URL without credentials, query, fragment or unsupported port')
if not re.fullmatch(r'[a-zA-Z0-9.-]+',parsed.hostname) or not re.fullmatch(r'/[a-zA-Z0-9/_-]*',parsed.path or '/'):
 raise SystemExit('Invalid hostname or path')
def git(path,*args):
 return subprocess.check_output(['git','-c','core.hooksPath=/dev/null','-C',str(path),*args],text=True,timeout=30).strip()
projects={}
for repo in sorted(source.parent.iterdir()):
 if repo.is_symlink() or not (repo/'.git').is_dir():continue
 if not re.fullmatch(r'[a-z0-9][a-z0-9_-]*',repo.name):continue
 if git(repo,'rev-parse','--show-toplevel')!=str(repo):raise SystemExit('Unexpected Git root')
 projects[repo.name]={'repository':str(repo),'origin':git(repo,'remote','get-url','origin'),'branch':git(repo,'symbolic-ref','--short','HEAD')}
 entry=projects[repo.name]
 candidates=['install-bridge.sh'] if repo.name=='blacksheep-bridge' else ['install.sh']
 for candidate in candidates:
  installer=repo/candidate
  if installer.is_file() and not installer.is_symlink():entry['installer']=candidate;break
 if repo.name!='blacksheep-bridge':entry['test_commands']=[]
if projects.get('blacksheep-bridge',{}).get('repository')!=str(source):raise SystemExit('Expected blacksheep-bridge repository')
if git(source,'status','--porcelain'):raise SystemExit('Uncommitted files in this checkout')
config={'schema_version':4,'environment':environment,'application_root':str(source),'project_root':str(source.parent),
 'profile':profile,'permissions':permissions,'auto_test_install':profile=='deployment','allow_diagnostic_commands':profile=='authoring',
 'api_url':url,'secrets_root':os.environ['BLACKSHEEP_SECRETS_ROOT'],'allow_http_deployment':True,'projects':projects}
p=source/'var/config/instance.json'
if p.is_symlink():raise SystemExit('Unexpected configuration symlink')
if p.exists():
 import time
 backup=source/'var/backups'/('instance-'+str(time.time_ns())+'.json');backup.write_bytes(p.read_bytes());backup.chmod(0o600)
tmp=p.with_suffix('.tmp');tmp.write_text(json.dumps(config,indent=2));tmp.chmod(0o640);tmp.replace(p)
print('Configured independent instance: '+environment+' ('+profile+')')
PY
chown root:www-data "$SOURCE/var/config/instance.json"
# Retire only a legacy worker whose executable belongs to THIS checkout.
if systemctl cat blacksheep-deploy.service 2>/dev/null | grep -Fq "$SOURCE/services/deploy_manager.py"; then
 systemctl disable --now blacksheep-deploy.service
fi
SERVICE="blacksheep-deploy-$ENVIRONMENT"
sed "s|@ROOT@|$SOURCE|g" "$SOURCE/deploy/blacksheep-deploy.service" > "/etc/systemd/system/$SERVICE.service"
chmod 0644 "/etc/systemd/system/$SERVICE.service"
systemd-analyze verify "/etc/systemd/system/$SERVICE.service"
bash "$SOURCE/install-bridge.sh"
systemctl daemon-reload
systemctl enable "$SERVICE.service" >/dev/null
systemctl restart "$SERVICE.service"
python3 - "$SOURCE" "$ENVIRONMENT" <<'PY'
import json,socket,sys,time
from pathlib import Path
path=Path(sys.argv[1])/'var/run/deploy/deploy.sock';environment=sys.argv[2]
for attempt in range(50):
 try:
  with socket.socket(socket.AF_UNIX) as sock:
   sock.settimeout(2);sock.connect(str(path));sock.sendall(b'{"action":"projects"}\n')
   reply=json.loads(sock.makefile('rb').readline())
  if reply.get('ok') is True and reply.get('environment')==environment:
   assert all(p['environments']==[environment] for p in reply['projects'])
   print('PASS: independent '+environment+' worker responds');break
 except (OSError,ValueError,KeyError):pass
 time.sleep(.2)
else:raise SystemExit('Worker not ready; inspect this instance unit')
PY
echo "READY: $ENVIRONMENT operates only within $(dirname "$SOURCE"). No cross-instance promotion."
