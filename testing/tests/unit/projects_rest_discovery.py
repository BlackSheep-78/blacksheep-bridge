import json,os,shutil,subprocess,tempfile
from pathlib import Path
source=Path(__file__).resolve().parents[3]
with tempfile.TemporaryDirectory(prefix='bridge-rest-') as name:
 root=Path(name)
 for folder in ['lib','public','var/config']:(root/folder).mkdir(parents=True,exist_ok=True)
 for f in ['lib/bridge_core.php','lib/tools_manifest.php','public/index.php','tools.manifest.json']:shutil.copy(source/f,root/f)
 (root/'var/config/instance.json').write_text(json.dumps({'schema_version':4,'application_root':str(root),'environment':'dev','api_url':'https://example.test/','secrets_root':str(root/'secrets'),'permissions':['projects','read'],'profile':'authoring','allow_diagnostic_commands':False}))
 php=os.environ.get('PHP_BIN', 'php')
 code="$_SERVER['REQUEST_METHOD']='GET';require $argv[1];"
 def discovery():
  p=subprocess.run([php,'-r',code,'--',str(root/'public/index.php')],capture_output=True,text=True,check=True)
  return next(r for r in json.loads(p.stdout)['requests'] if 'actions' in r)
 d=discovery();assert 'projects' in d['actions'] and d['parameters']['projects']['inputSchema']['additionalProperties'] is False
 print('PASS: REST discovery uses manifest even with diagnostics disabled')
 m=json.loads((root/'tools.manifest.json').read_text());m['tools'][0]['x-bridge']['enabled']=False;(root/'tools.manifest.json').write_text(json.dumps(m))
 d=discovery();assert 'projects' not in d['actions'] and 'projects' not in d['parameters'];assert 'read' in d['actions']
 print('PASS: REST discovery hides disabled projects while retaining other actions')
 (root/'tools.manifest.json').write_text('{bad json');d=discovery();assert 'projects' not in d['actions'] and 'projects' not in d['parameters']
 print('PASS: REST discovery fails closed for invalid manifest')
