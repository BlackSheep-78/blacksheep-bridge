#!/usr/bin/env bash
# Manual bootstrap from the development checkout. Never call through this worker.
set -Eeuo pipefail
[[ $EUID -eq 0 ]] || { echo 'Run as root.'; exit 1; }
SOURCE=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
[[ "$SOURCE" == /srv/dev/blacksheep-bridge ]] || { echo "Run from /srv/dev/blacksheep-bridge."; exit 1; }
[[ -f /etc/blacksheep-bridge/paths.env ]] || { echo 'Missing shared paths configuration.'; exit 1; }
source /etc/blacksheep-bridge/paths.env
export BLACKSHEEP_SECRETS_ROOT
python3 - "$SOURCE" <<'PY'
import ast,json,re,subprocess,sys
from pathlib import Path
live_root=Path('/srv/apps');dev_root=Path('/srv/dev');source=Path(sys.argv[1])
def git(path,*args):
 return subprocess.check_output(['/usr/bin/git','-c','core.hooksPath=/dev/null','-C',str(path),*args],text=True,timeout=30).strip()
projects={}
for live in sorted(live_root.iterdir()):
 if live.name=='secrets' or live.is_symlink() or not live.is_dir() or not (live/'.git').is_dir():continue
 if not re.fullmatch(r'[a-z0-9][a-z0-9_-]*',live.name):raise SystemExit('Unsupported project name')
 dev=dev_root/live.name
 if dev.is_symlink() or not (dev/'.git').is_dir():raise SystemExit('Missing independent dev clone: '+str(dev))
 origin=git(live,'remote','get-url','origin');branch=git(live,'symbolic-ref','--short','HEAD')
 for repo in (dev,live):
  if git(repo,'rev-parse','--show-toplevel')!=str(repo):raise SystemExit('Unexpected Git root')
  if git(repo,'remote','get-url','origin')!=origin or git(repo,'symbolic-ref','--short','HEAD')!=branch:raise SystemExit('Origin/branch mismatch: '+str(repo))
  if git(repo,'status','--porcelain'):raise SystemExit('Uncommitted files: '+str(repo))
 projects[live.name]={'repository':str(dev),'live_repository':str(live),'origin':origin,'branch':branch}
if 'blacksheep-bridge' not in projects:raise SystemExit('Bridge registry missing')
ast.parse((source/'services/deploy_manager.py').read_text())
p=source/'var/config/deploy.json';p.parent.mkdir(parents=True,exist_ok=True)
if p.is_symlink():raise SystemExit('Unexpected registry symlink')
tmp=p.with_suffix('.tmp');tmp.write_text(json.dumps({'schema_version':2,'projects':projects},indent=2));tmp.chmod(0o600);tmp.replace(p)
print('Registered dev/live pairs: '+', '.join(projects))
PY
install -d -o root -g root -m 0755 "$SOURCE/var" "$SOURCE/var/run"
install -d -o root -g www-data -m 0750 "$SOURCE/var/run/deploy"
install -d -o root -g root -m 0700 "$SOURCE/var/config" "$SOURCE/var/jobs"
bash "$SOURCE/install-bridge.sh"
install -o root -g root -m 0644 "$SOURCE/deploy/blacksheep-deploy.service" /etc/systemd/system/blacksheep-deploy.service
systemd-analyze verify /etc/systemd/system/blacksheep-deploy.service
systemctl daemon-reload
systemctl enable blacksheep-deploy.service >/dev/null
systemctl restart blacksheep-deploy.service
# Retry actual request/response readiness, rather than accepting a stale socket file.
python3 - "$SOURCE" <<'PY'
import json,socket,sys,time
from pathlib import Path
path=Path(sys.argv[1])/'var/run/deploy/deploy.sock'
for attempt in range(50):
 try:
  with socket.socket(socket.AF_UNIX) as sock:
   sock.settimeout(2);sock.connect(str(path));sock.sendall(b'{"action":"projects"}\n')
   reply=json.loads(sock.makefile('rb').readline())
  if reply.get('ok') is True and any(p['project']=='blacksheep-bridge' for p in reply['projects']):
   print('PASS: development worker responds');break
 except (OSError,ValueError,KeyError):pass
 time.sleep(.2)
else:raise SystemExit('Worker not ready; inspect journalctl -u blacksheep-deploy.service')
PY
systemctl is-active --quiet blacksheep-deploy.service
echo 'READY: pulls target /srv/dev; tested commits are promoted to /srv/apps.'
