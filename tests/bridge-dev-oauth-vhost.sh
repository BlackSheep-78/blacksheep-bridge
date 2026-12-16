#!/usr/bin/env bash
set -Eeuo pipefail
[[ $EUID -eq 0 ]] || { echo "STOP: root required"; exit 1; }
HOST="dev.bridge.blacksheep-node-c04fe.com"
ROOT="/srv/apps/blacksheep-bridge"
[[ -f "$ROOT/public/oauth-metadata.php" && -f "$ROOT/public/oauth-protected-resource-metadata.php" ]] || { echo "STOP: OAuth PHP files missing"; exit 1; }
python3 - "$HOST" "$ROOT" <<'PY'
import pathlib,re,sys,subprocess,shutil,datetime
host,root=sys.argv[1:]
base=pathlib.Path('/etc/apache2/sites-available')
files=[p for p in base.iterdir() if p.is_file() and not p.is_symlink() and p.suffix=='.conf']
matches=[]
for p in files:
    s=p.read_text()
    for m in re.finditer(r'<VirtualHost\b[^>]*>.*?</VirtualHost>',s,re.S|re.I):
        block=m.group()
        if re.search(r'(?im)^\s*ServerName\s+'+re.escape(host)+r'\s*$',block) and re.search(r'<VirtualHost[^>]*:443',block,re.I):
            matches.append((p,s,m,block))
if len(matches)!=1: raise SystemExit(f'STOP: expected exactly one DEV :443 vhost; found {len(matches)}')
p,s,m,block=matches[0]
if not (pathlib.Path('/etc/apache2/sites-enabled')/p.name).exists():
    raise SystemExit('STOP: DEV vhost is not enabled by matching filename')
aliases=[
 ('/.well-known/oauth-authorization-server','oauth-metadata.php'),
 ('/.well-known/oauth-protected-resource/mcp.php','oauth-protected-resource-metadata.php'),
 ('/.well-known/oauth-protected-resource','oauth-protected-resource-metadata.php'),
]
new=block
for url,php in aliases:
    line=f'    Alias "{url}" "{root}/public/{php}"'
    if re.search(r'(?m)^\s*Alias\s+"?'+re.escape(url)+r'"?\s+',new):
        print(f'Already present: {url}');continue
    new=new.replace('</VirtualHost>',line+'\n</VirtualHost>',1)
if new==block:
    print('No changes needed.');sys.exit(0)
backup=p.with_name(p.name+'.pre-oauth-'+datetime.datetime.now().strftime('%Y%m%d%H%M%S'))
shutil.copy2(p,backup)
p.write_text(s[:m.start()]+new+s[m.end():])
check=subprocess.run(['apache2ctl','-t'],capture_output=True,text=True)
if check.returncode:
    shutil.copy2(backup,p)
    raise SystemExit('STOP: Apache syntax failed; restored backup.\n'+check.stderr)
reload=subprocess.run(['systemctl','reload','apache2'],capture_output=True,text=True)
if reload.returncode:
    shutil.copy2(backup,p)
    subprocess.run(['apache2ctl','-t'])
    subprocess.run(['systemctl','reload','apache2'])
    raise SystemExit('STOP: Apache reload failed; restored backup.\n'+reload.stderr)
print('Updated DEV 443 vhost:',p,'Backup:',backup)
PY
python3 "$ROOT/tests/run_oauth.py" "https://$HOST" | tee /tmp/bridge-oauth-dev-report.txt
