from test_fixture_preflight import FixturePreflightTests
import importlib.util,json,subprocess,tempfile,time,unittest,shutil,io
from pathlib import Path
from unittest.mock import Mock,patch
spec=importlib.util.spec_from_file_location('deploy',Path(__file__).parent/'services/deploy_manager.py')
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
class Manager(m.Manager):
 def health(self):return []
 def test_commit(self,job,commit,worktree=False):
  self.validate();(self.state/('tested-blacksheep-bridge-'+commit+'.json')).write_text(json.dumps({'passed':True,'commit':commit}))
class Fixture(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)
  self.origin=self.root/'origin.git';self.author=self.root/'author'
  self.cmd('git','init','--bare',str(self.origin));self.cmd('git','clone',str(self.origin),str(self.author))
  self.cmd('git','-C',str(self.author),'config','user.email','test@example.invalid');self.cmd('git','-C',str(self.author),'config','user.name','Test')
  self.initial=self.commit('initial','echo Installed > installed\n');self.repos={};self.managers={}
  for env in ('dev','live'):
   repo=self.root/env/'blacksheep-bridge';repo.parent.mkdir();self.cmd('git','clone',str(self.origin),str(repo));self.repos[env]=repo
   config={'repository':str(repo),'origin':str(self.origin),'branch':self.cmd('git','-C',str(repo),'symbolic-ref','--short','HEAD'),'environment':env,'permissions':list(m.AUTHORING_ACTIONS),'installer':'install-bridge.sh','project':'blacksheep-bridge','api_url':'http://'+env+'.example.invalid/'}
   self.managers[env]=Manager(config,self.root/(env+'-state'))
 def cmd(self,*args):return subprocess.check_output(args,stderr=subprocess.STDOUT,text=True).strip()
 def head(self,env):return self.cmd('git','-C',str(self.repos[env]),'rev-parse','HEAD')
 def commit(self,message,script):
  (self.author/'install-bridge.sh').write_text(script)
  self.cmd('git','-C',str(self.author),'add','-A');self.cmd('git','-C',str(self.author),'commit','-m',message);self.cmd('git','-C',str(self.author),'push','origin','HEAD')
  return self.cmd('git','-C',str(self.author),'rev-parse','HEAD')
 def wait(self,env,action,**kw):
  manager=self.managers[env];response=manager.request({'action':action,**kw})
  for _ in range(500):
   job=manager.request({'action':'status','job_id':response['job_id']})['job']
   if job['state'] not in ('running','queued'):return job
   time.sleep(.01)
  self.fail('Timed out')
 def prepare(self,env):
  commit=self.commit('update','echo New > installed\n');self.assertEqual(self.wait(env,'pull')['state'],'succeeded');self.assertEqual(self.wait(env,'test',commit=commit)['state'],'succeeded');return commit
class IsolationTests(Fixture):
 def test_dev_updates_only_itself(self):
  commit=self.prepare('dev');self.managers['dev'].worker_revision=commit;self.assertEqual(self.wait('dev','install',commit=commit)['state'],'succeeded');self.assertEqual(self.head('live'),self.initial)
  self.assertTrue((self.repos['dev']/'installed').exists());self.assertFalse((self.repos['live']/'installed').exists())
 def test_live_updates_only_itself(self):
  commit=self.prepare('live');self.managers['live'].worker_revision=commit;self.assertEqual(self.wait('live','install',commit=commit)['state'],'succeeded');self.assertEqual(self.head('dev'),self.initial)
  self.assertTrue((self.repos['live']/'installed').exists());self.assertFalse((self.repos['dev']/'installed').exists())
 def test_peer_checkout_can_be_absent(self):
  shutil.rmtree(self.repos['live']);commit=self.prepare('dev');self.managers['dev'].worker_revision=commit;self.assertEqual(self.wait('dev','install',commit=commit)['state'],'succeeded')
 def test_other_environment_rejected_for_all_actions(self):
  for env,manager in self.managers.items():
   for action in ('pull','test','install','status'):
    with self.assertRaises(ValueError):manager.request({'action':action,'environment':'live' if env=='dev' else 'dev','commit':'a'*40,'job_id':'a'*32})
 def test_peer_receipt_does_not_authorize_install(self):
  commit=self.prepare('dev');self.wait('live','pull');job=self.wait('live','install',commit=commit);self.assertEqual(job['state'],'failed');self.assertIn('successful local test',job['error'])
 def test_status_cannot_read_peer_job(self):
  job=self.wait('dev','pull')
  with self.assertRaises(ValueError):self.managers['live'].request({'action':'status','job_id':job['job_id']})
 def test_untested_commit_cannot_install(self):self.assertEqual(self.wait('dev','install',commit=self.initial)['state'],'failed')
 def test_wrong_commit_cannot_test(self):self.assertEqual(self.wait('dev','test',commit='0'*40)['state'],'failed')
 def test_dirty_checkout_preserved(self):
  p=self.repos['dev']/'local';p.write_text('keep');self.assertEqual(self.wait('dev','pull')['state'],'failed');self.assertEqual(p.read_text(),'keep')
 def test_origin_mismatch_refused(self):
  self.managers['dev'].config['origin']='invalid';self.assertEqual(self.wait('dev','pull')['state'],'failed')
 def test_worker_changes_require_local_bootstrap(self):
  (self.author/'services').mkdir();(self.author/'services/deploy_manager.py').write_text('# changed\n');commit=self.prepare('dev');job=self.wait('dev','install',commit=commit)
  self.assertEqual(job['state'],'failed');self.assertIn('manual bootstrap',job['error'])
 def test_installer_failure_does_not_change_peer(self):
  commit=self.commit('failure','exit 7\n');self.wait('dev','pull');self.wait('dev','test',commit=commit);self.managers['dev'].worker_revision=commit;job=self.wait('dev','install',commit=commit)
  self.assertEqual(job['state'],'failed');self.assertEqual(job['installer_exit_code'],7);self.assertEqual(self.head('live'),self.initial)
 def test_concurrent_job_refused(self):
  self.managers['dev'].active='busy'
  with self.assertRaises(ValueError):self.managers['dev'].request({'action':'pull'})
 def test_invalid_requests(self):
  for data in ({'action':'shell'},{'action':'install','commit':'HEAD'},{'action':'status','job_id':'../../file'}):
   with self.assertRaises(ValueError):self.managers['dev'].request(data)
 def test_recovery_is_local(self):
  self.managers['dev'].save({'job_id':'a'*32,'state':'running'});self.managers['dev'].recover();self.assertEqual(json.loads((self.managers['dev'].state/('a'*32+'.json')).read_text())['state'],'interrupted');self.assertFalse(list(self.managers['live'].state.glob('*.json')))
 def test_real_test_runner_uses_only_own_checkout(self):
  manager=self.managers['live']
  with patch.object(m.subprocess,'run',return_value=Mock(returncode=0)) as run,patch.object(manager,'validate_at'),patch.object(manager,'git',return_value=self.initial):m.Manager.test_commit(manager,{'job_id':'b'*32},self.initial)
  self.assertEqual(run.call_count,5);self.assertTrue(all(c.kwargs['cwd']==str(self.repos['live']) for c in run.call_args_list))
 def test_failed_tests_do_not_create_receipt(self):
  manager=self.managers['dev']
  with patch.object(m.subprocess,'run',return_value=Mock(returncode=1)):
   with self.assertRaises(RuntimeError):m.Manager.test_commit(manager,{'job_id':'c'*32},self.initial)
  self.assertFalse(list(manager.state.glob('tested-*.json')))
 def test_terminal_status_allows_next_job(self):
  job=self.wait('dev','pull');self.assertEqual(self.wait('dev','test',commit=job['commit'])['state'],'succeeded')
class RegistryTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)/'instance'
  self.config={'permissions':list(m.AUTHORING_ACTIONS),'environment':'dev','project_root':str(self.root),'api_url':'http://dev.example.invalid/','projects':{'blacksheep-bridge':{'repository':str(self.root/'blacksheep-bridge'),'origin':'example','branch':'main'}}}
 def registry(self):return m.Registry(self.config,self.root/'jobs')
 def test_discovery_advertises_only_local_environment(self):
  reply=self.registry().request({'action':'projects'});self.assertEqual(reply['environment'],'dev');self.assertEqual(reply['projects'][0]['environments'],['dev']);self.assertNotIn('origin',json.dumps(reply))
 def test_peer_repository_path_refused(self):
  self.config['projects']['blacksheep-bridge']['repository']=str(self.root.parent/'peer'/'blacksheep-bridge')
  with self.assertRaises(ValueError):self.registry()
 def test_symlink_to_peer_refused(self):
  self.root.mkdir();(self.root/'blacksheep-bridge').symlink_to(self.root.parent/'peer')
  with self.assertRaises(ValueError):self.registry()
 def test_cross_environment_discovery_refused(self):
  with self.assertRaises(ValueError):self.registry().request({'action':'projects','environment':'live'})
 def test_project_path_traversal_refused(self):
  with self.assertRaises(ValueError):self.registry().request({'action':'pull','project':'../peer'})
class HandlerTests(unittest.TestCase):
 def test_worker_error_has_trace(self):
  h=m.Handler.__new__(m.Handler);h.request=Mock();h.server=Mock();h.server.manager.request.side_effect=ValueError('Rejected');h.rfile=io.BytesIO(b'{"action":"projects"}\n');h.wfile=io.BytesIO();h.handle();result=json.loads(h.wfile.getvalue());self.assertFalse(result['ok']);self.assertFalse(result['trace'][-1]['ok'])
 def test_diagnostic_command(self):
  spec=importlib.util.spec_from_file_location('diag',Path(__file__).parent/'services/diagnostic_service.py');diag=importlib.util.module_from_spec(spec);spec.loader.exec_module(diag)
  h=diag.Handler.__new__(diag.Handler);h.request=Mock();h.rfile=io.BytesIO(b'{"operation":"command","command":"whoami"}\n');h.wfile=io.BytesIO();h.handle();self.assertTrue(json.loads(h.wfile.getvalue())['ok'])
class WorkerProcessTests(Fixture):
 def test_same_worker_code_runs_independently_with_two_configs(self):
  import socket,sys
  try:
   probe=socket.socket(socket.AF_UNIX);probe.close()
  except PermissionError:self.skipTest('This workspace blocks Unix sockets; run this test on the server')
  workers={}
  def request(env,data):
   with socket.socket(socket.AF_UNIX) as sock:
    sock.settimeout(2);sock.connect(str(self.repos[env]/'var/run/deploy/deploy.sock'));sock.sendall((json.dumps(data)+'\n').encode());return json.loads(sock.makefile('rb').readline())
  for env,repo in self.repos.items():
   (repo/'services').mkdir();shutil.copyfile(Path(__file__).parent/'services/deploy_manager.py',repo/'services/deploy_manager.py');shutil.copyfile(Path(__file__).parent/'services/file_access.py',repo/'services/file_access.py')
   (repo/'var/config').mkdir(parents=True);(repo/'var/run/deploy').mkdir(parents=True)
   config={'schema_version':4,'permissions':list(m.AUTHORING_ACTIONS),'environment':env,'application_root':str(repo),'project_root':str(repo.parent),'api_url':'http://'+env+'.example.invalid/','projects':{'blacksheep-bridge':dict(self.managers[env].config)}}
   path=repo/'var/config/instance.json';path.write_text(json.dumps(config))
   process=subprocess.Popen([sys.executable,str(repo/'services/deploy_manager.py'),'--config',str(path)],stdout=subprocess.DEVNULL,stderr=subprocess.PIPE);workers[env]=process
   def stop(p=process):
    if p.poll() is None:p.terminate()
    p.wait(timeout=5);p.stderr.close()
   self.addCleanup(stop)
   for _ in range(100):
    try:
     reply=request(env,{'action':'projects'});break
    except OSError:
     if process.poll() is not None:self.fail(process.stderr.read().decode())
     time.sleep(.02)
   else:self.fail('Worker socket did not become ready')
   self.assertEqual(reply['environment'],env);self.assertEqual(reply['projects'][0]['environments'],[env])
   self.assertFalse(request(env,{'action':'projects','environment':'live' if env=='dev' else 'dev'})['ok'])
  workers['live'].terminate();workers['live'].wait(timeout=5)
  self.assertTrue(request('dev',{'action':'projects'})['ok'])

class AcceptanceJobTests(Fixture):
 def runner(self, fail=False):
  repo=self.repos['dev'];folder=repo/'testing';(folder/'playbooks').mkdir(parents=True)
  (folder/'tests.json').write_text('{"tests":[]}')
  (folder/'test-manifest.json').write_text('{"tests":[]}')
  (folder/'playbooks'/'acceptance.json').write_text('{"name":"acceptance"}')
  (folder/'play.py').write_text("""import argparse,time
p=argparse.ArgumentParser();p.add_argument('--playbook');p.add_argument('--host');p.add_argument('--dry-run',action='store_true');a=p.parse_args()
assert a.playbook=='acceptance' and a.host=='dev'
print('runner progress',flush=True)
time.sleep(.2)
raise SystemExit(FAIL)
""".replace('FAIL','1' if fail else '0'))
  self.cmd('git','-C',str(repo),'config','user.name','Test');self.cmd('git','-C',str(repo),'config','user.email','test@example.invalid')
  self.cmd('git','-C',str(repo),'add','testing');self.cmd('git','-C',str(repo),'commit','-m','test runner')
  return self.managers['dev']
 def done(self,manager,response):
  for _ in range(500):
   job=manager.request({'action':'status','job_id':response['job_id']})['job']
   if job['state'] not in ('running','queued'):return job
   time.sleep(.01)
  self.fail('Acceptance job did not finish')
 def test_acceptance_success_and_dry_run(self):
  manager=self.runner()
  for dry in (True,False):
   job=self.done(manager,manager.request({'action':'test','suite':'acceptance','dry_run':dry}))
   self.assertEqual(job['state'],'succeeded');self.assertIn('runner progress',job['log_tail'])
 def test_acceptance_failure_and_no_install_receipt(self):
  manager=self.runner(True);job=self.done(manager,manager.request({'action':'test','suite':'acceptance'}))
  self.assertEqual(job['state'],'failed');self.assertEqual(job['exit_code'],1)
  self.assertFalse((manager.state/('tested-blacksheep-bridge-'+job['commit']+'.json')).exists())
 def test_acceptance_keeps_git_available_and_rejects_duplicate(self):
  manager=self.runner();response=manager.request({'action':'test','suite':'acceptance'})
  self.assertTrue(manager.request({'action':'git_status'})['ok'])
  with self.assertRaises(ValueError):manager.request({'action':'test','suite':'acceptance'})
  self.assertEqual(self.done(manager,response)['state'],'succeeded')
 def test_acceptance_rejects_live_and_unsafe_arguments(self):
  manager=self.runner()
  for fields in ({'playbook':'all'},{'include_live':True},{'group':'dev'},{'dry_run':'yes'},{'command':'sh'}):
   with self.assertRaises(ValueError):manager.request({'action':'test','suite':'acceptance',**fields})
  with self.assertRaises(ValueError):manager.request({'action':'test','suite':'acceptance','environment':'live'})
  manager.permissions=frozenset(m.DEPLOYMENT_ACTIONS)
  with self.assertRaises(ValueError):manager.request({'action':'test','suite':'acceptance'})

class WorkerUpdateTests(Fixture):
 def test_new_bridge_commit_refreshes_worker_even_without_known_worker_file_changes(self):
  manager=self.managers['dev'];commit=self.prepare('dev');job={'trace':[]}
  with patch.object(manager,'start_worker_update') as updater,patch.object(manager,'execute_installer') as installer:
   manager.install(job,commit)
  updater.assert_called_once_with(job);installer.assert_not_called()
 def test_same_bridge_commit_uses_normal_installer(self):
  manager=self.managers['dev'];manager.test_commit({},self.initial);job={'trace':[]}
  with patch.object(manager,'start_worker_update') as updater,patch.object(manager,'execute_installer') as installer:
   manager.install(job,self.initial)
  updater.assert_not_called();installer.assert_called_once_with(job,manager.repo);self.assertEqual(job['commit'],self.initial)
 def test_other_project_install_does_not_refresh_bridge_worker(self):
  manager=self.managers['dev'];commit=self.prepare('dev');manager.config.update(project='blacksheep-storm',test_commands=[]);job={'trace':[]}
  with patch.object(manager,'start_worker_update') as updater,patch.object(manager,'execute_installer') as installer:
   manager.install(job,commit)
  updater.assert_not_called();installer.assert_called_once_with(job,manager.repo);self.assertEqual(job['health_check'],'not_configured')
 def job(self):
  return {'job_id':'e'*32,'action':'install','environment':'dev','state':'running','requested_commit':self.initial,'trace':[]}
 def helper(self):
  repo=self.repos['dev'];(repo/'services').mkdir();(repo/'services/worker_update.py').write_text('# updater\n')
 def test_worker_update_handoff_uses_independent_systemd_unit(self):
  self.helper();manager=self.managers['dev'];job=self.job()
  with patch.object(m.subprocess,'run',return_value=Mock(returncode=0)) as launch:
   manager.start_worker_update(job)
  command=launch.call_args.args[0]
  self.assertEqual(command[0],'systemd-run');self.assertIn('--unit=blacksheep-update-dev-'+job['job_id'],command)
  self.assertTrue(job['external_worker_update']);self.assertEqual((manager.state/'worker-update.pending').read_text(),job['job_id'])
 def test_worker_update_launch_failure_removes_pending_marker(self):
  self.helper();manager=self.managers['dev'];job=self.job()
  with patch.object(m.subprocess,'run',side_effect=RuntimeError('launch failed')):
   with self.assertRaises(RuntimeError):manager.start_worker_update(job)
  self.assertFalse((manager.state/'worker-update.pending').exists());self.assertNotIn('external_worker_update',job)
 def test_recovery_preserves_live_external_updater(self):
  manager=self.managers['dev'];job=self.job();job.update(external_worker_update=True,updater_unit='blacksheep-update-dev-'+job['job_id']);manager.save(job)
  with patch.object(m.subprocess,'run',return_value=Mock(returncode=0)):manager.recover()
  self.assertEqual(json.loads((manager.state/(job['job_id']+'.json')).read_text())['state'],'running')
 def test_recovery_marks_dead_updater_interrupted(self):
  manager=self.managers['dev'];job=self.job();job.update(external_worker_update=True,updater_unit='blacksheep-update-dev-'+job['job_id']);manager.save(job);(manager.state/'worker-update.pending').write_text(job['job_id'])
  with patch.object(m.subprocess,'run',return_value=Mock(returncode=3)):manager.recover()
  self.assertEqual(json.loads((manager.state/(job['job_id']+'.json')).read_text())['state'],'interrupted');self.assertFalse((manager.state/'worker-update.pending').exists())
 def test_external_updater_finishes_same_job_after_bootstrap(self):
  self.exercise_updater(False)
 def test_external_updater_preserves_bootstrap_failure(self):
  self.exercise_updater(True)
 def exercise_updater(self,fail):
  spec=importlib.util.spec_from_file_location('updater',Path(__file__).parent/'services/worker_update.py');up=importlib.util.module_from_spec(spec);spec.loader.exec_module(up)
  root=self.repos['dev'];(root/'var/config').mkdir(parents=True);state=root/'var/jobs';state.mkdir();config=root/'var/config/instance.json';config.write_text(json.dumps({'application_root':str(root),'environment':'dev','profile':'authoring','api_url':'http://dev.example.invalid/'}))
  job=self.job();job['external_worker_update']=True;(state/(job['job_id']+'.json')).write_text(json.dumps(job));(state/'worker-update.pending').write_text(job['job_id'])
  sock=Mock();sock.makefile.return_value.readline.return_value=json.dumps({'ok':True,'environment':'dev','worker_commit':self.initial}).encode()+b'\n';context=Mock();context.__enter__=Mock(return_value=sock);context.__exit__=Mock(return_value=False)
  with patch.object(up,'__file__',str(root/'services/worker_update.py')),patch.object(up.subprocess,'check_output',side_effect=[self.initial+'\n','',self.initial+'\n']),patch.object(up.subprocess,'run',return_value=Mock(returncode=7 if fail else 0)) as install,patch.object(up.socket,'socket',return_value=context):
   code=up.update(config,job['job_id'])
  saved=json.loads((state/(job['job_id']+'.json')).read_text());self.assertEqual(code,1 if fail else 0);self.assertEqual(saved['state'],'failed' if fail else 'succeeded');self.assertFalse((state/'worker-update.pending').exists());self.assertEqual(install.call_args.args[0][2:],['--environment','dev','--profile','authoring','--url','http://dev.example.invalid/'])

class ApplicationInstallerTests(Fixture):
 def test_new_fixed_application_installer_is_discovered(self):
  manager=self.managers['dev'];manager.config.update(project='blacksheep-storm');manager.config.pop('installer',None)
  self.assertNotIn('install',manager.actions())
  (manager.repo/'install.sh').write_text('#!/bin/bash\ntrue\n')
  self.assertIn('install',manager.actions());self.assertEqual(manager.config['installer'],'install.sh')
 def test_symlink_application_installer_is_not_discovered(self):
  manager=self.managers['dev'];manager.config.update(project='blacksheep-storm');manager.config.pop('installer',None)
  (manager.repo/'install.sh').symlink_to(manager.repo/'install-bridge.sh')
  self.assertNotIn('install',manager.actions())

class ManifestInstallerReceiptTests(Fixture):
 def manifest_manager(self,*,passing=True,auto_test=False,manifest='valid',project='blacksheep-storm'):
  # Commit a real repository-owned unittest in a disposable local clone.
  author=self.author
  (author/'tests'/'unit').mkdir(parents=True)
  for relative in ('tests/__init__.py','tests/unit/__init__.py'):
   (author/relative).write_text('')
  (author/'tests/unit/test_receipt.py').write_text(
   'import unittest\nclass ReceiptTest(unittest.TestCase):\n def test_result(self): self.assertTrue(%s)\n' % passing)
  path=author/'bridge-tests.json'
  if manifest=='valid':
   path.write_text(json.dumps({'version':1,'tests':['tests/unit/test_receipt.py']}))
  elif manifest=='malformed':
   path.write_text('not json')
  elif manifest=='symlink':
   path.symlink_to('nonexistent-manifest.json')
  commit=self.commit('manifest test fixture','echo Installed > installed\n')
  manager=self.real_manager(auto_test=auto_test,project=project)
  self.assertEqual(self.wait('dev','pull')['state'],'succeeded')
  return manager,commit
 def real_manager(self,*,auto_test=False,project='blacksheep-storm'):
  old=self.managers['dev'];config=dict(old.config, project=project,test_commands=[],auto_test_install=auto_test)
  manager=m.Manager(config,old.state);self.managers['dev']=manager;return manager
 def receipt(self,manager,commit):
  return manager.state/('tested-blacksheep-storm-'+commit+'.json')
 def assert_no_install(self,job):
  self.assertEqual(job['state'],'failed');self.assertNotIn('installer_exit_code',job)
  self.assertFalse((self.repos['dev']/'installed').exists())
 def test_manifest_install_without_receipt_rejected(self):
  manager,commit=self.manifest_manager();job=self.wait('dev','install',commit=commit)
  self.assert_no_install(job);self.assertIn('successful local test',job['error'])
 def test_manifest_install_preserves_valid_receipt(self):
  manager,commit=self.manifest_manager();tested=self.wait('dev','test',commit=commit)
  self.assertEqual(tested['state'],'succeeded',tested);receipt=self.receipt(manager,commit);before=receipt.read_bytes()
  job=self.wait('dev','install',commit=commit);self.assertEqual(job['state'],'succeeded',job)
  self.assertEqual(job['installer_exit_code'],0);self.assertEqual(receipt.read_bytes(),before)
 def test_manifest_install_rejects_wrong_commit_and_malformed_receipt(self):
  manager,commit=self.manifest_manager();receipt=self.receipt(manager,commit)
  for content in ('not json',json.dumps({'passed':True,'commit':'0'*40}),json.dumps({'passed':False,'commit':commit})):
   with self.subTest(content=content):
    receipt.write_text(content);job=self.wait('dev','install',commit=commit);self.assert_no_install(job)
    self.assertIn('successful local test',job['error'])
 def test_symlink_receipt_is_not_trusted(self):
  manager,commit=self.manifest_manager();receipt=self.receipt(manager,commit)
  target=manager.state/'linked-receipt.json';target.write_text(json.dumps({'commit':commit,'passed':True}));receipt.symlink_to(target)
  job=self.wait('dev','install',commit=commit);self.assert_no_install(job)
  self.assertIn('successful local test',job['error'])
 def test_malformed_manifest_is_not_a_testless_exemption(self):
  manager,commit=self.manifest_manager(manifest='malformed');job=self.wait('dev','install',commit=commit)
  self.assert_no_install(job)
 def test_explicit_bridge_manifest_test_commands_are_not_empty_noop(self):
  manager,commit=self.manifest_manager(passing=False,project='blacksheep-bridge')
  job=self.wait('dev','test',commit=commit);self.assertEqual(job['state'],'failed')
  self.assertIn('Instance tests failed',job['error'])
  self.assertFalse((manager.state/('tested-blacksheep-bridge-'+commit+'.json')).exists())
 def test_manifest_install_auto_tests_and_records_receipt(self):
  manager,commit=self.manifest_manager(auto_test=True);receipt=self.receipt(manager,commit)
  self.assertFalse(receipt.exists());job=self.wait('dev','install',commit=commit)
  self.assertEqual(job['state'],'succeeded',job);self.assertEqual(job['installer_exit_code'],0)
  self.assertEqual(json.loads(receipt.read_text()),{'commit':commit,'passed':True,'job_id':job['job_id']})
 def test_manifest_install_auto_test_failure_blocks_installer(self):
  manager,commit=self.manifest_manager(auto_test=True,passing=False);job=self.wait('dev','install',commit=commit)
  self.assert_no_install(job);self.assertIn('Instance tests failed',job['error']);self.assertFalse(self.receipt(manager,commit).exists())
 def test_invalid_manifest_is_not_a_testless_exemption(self):
  manager,commit=self.manifest_manager(manifest='symlink');job=self.wait('dev','install',commit=commit)
  self.assert_no_install(job);self.assertIn('Missing regular repository test manifest',job['error'])
 def test_no_manifest_keeps_testless_application_install_policy(self):
  manager=self.real_manager();self.assertNotIn('test',manager.actions())
  with self.assertRaisesRegex(ValueError,'No tests configured'):
   manager.request({'action':'test','commit':self.initial})
  job=self.wait('dev','install',commit=self.initial);self.assertEqual(job['state'],'succeeded',job)
  self.assertEqual(job['installer_exit_code'],0);self.assertFalse(self.receipt(manager,self.initial).exists())

class RepositoryCreationTests(unittest.TestCase):
 def setUp(self):
  spec=importlib.util.spec_from_file_location('provision',Path(__file__).parent/'services/repository_provision.py');self.p=importlib.util.module_from_spec(spec);spec.loader.exec_module(self.p)
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)
  self.app=self.root/'blacksheep-bridge';(self.app/'var/config').mkdir(parents=True)
  self.config=self.app/'var/config/instance.json';self.secrets=self.root/'secrets';(self.secrets/'blacksheep-bridge').mkdir(parents=True)
  self.config.write_text(json.dumps({'project_root':str(self.root),'application_root':str(self.app),'secrets_root':str(self.secrets),'environment':'dev','projects':{}}));self.config.chmod(0o640)
  self.home=self.root/'home';(self.home/'.ssh').mkdir(parents=True);(self.home/'.ssh/github-verified-ed25519').write_text('verified host')
  self.data={'name':'blacksheep-storm','owner':'BlackSheep-78'}
 def test_validates_names_and_rejects_credentials_in_requests(self):
  for extra in ({'name':'../outside'},{'name':'Uppercase'},{'owner':'user/path'},{'private':'false'},{'token':'secret'}):
   with self.assertRaises(ValueError):self.p.validate(dict(self.data,**extra))
 def test_missing_credential_stops_before_github(self):
  with self.assertRaisesRegex(ValueError,'GitHub setup required'):self.p.provision(self.config,self.data,lambda **kw:None)
 def test_credential_permissions_enforced(self):
  key=self.secrets/'token';key.write_text('secret');key.chmod(0o644)
  with self.assertRaises(ValueError):self.p.GitHub(key)
 def test_credential_symlink_rejected(self):
  real=self.secrets/'real';real.write_text('secret');real.chmod(0o600);link=self.secrets/'link';link.symlink_to(real)
  with self.assertRaises(OSError):self.p.GitHub(link)
 def test_existing_directory_is_preserved(self):
  path=self.root/'blacksheep-storm';path.mkdir();(path/'existing').write_text('keep')
  with self.assertRaises(ValueError):self.p.provision(self.config,self.data,lambda **kw:None)
  self.assertEqual((path/'existing').read_text(),'keep')
 def test_github_error_does_not_expose_token_or_response_body(self):
  import urllib.error
  token=self.secrets/'token';token.write_text('sensitive-credential');token.chmod(0o600)
  client=self.p.GitHub(token);opener=Mock();opener.open.side_effect=urllib.error.HTTPError('https://api.github.com/user/repos',403,'sensitive-credential',None,io.BytesIO(b'sensitive-credential'))
  with patch.object(self.p.urllib.request,'build_opener',return_value=opener):
   with self.assertRaises(RuntimeError) as caught:client.request('POST','/user/repos',{})
  self.assertNotIn('sensitive-credential',str(caught.exception))
 def test_success_creates_private_repo_key_clone_and_registration(self):
  self.exercise(False)
 def test_wrong_owner_rejected_before_creation(self):
  self.exercise(True)
 def exercise(self,wrong_owner):
  client=Mock();client.request.side_effect=[{'login':'Other' if wrong_owner else 'BlackSheep-78'}, {'full_name':'BlackSheep-78/blacksheep-storm'},{}]
  def command(args,**kw):
   if args[0]=='ssh-keygen':
    key=Path(args[-1]);key.write_text('private-key');Path(str(key)+'.pub').write_text('ssh-ed25519 public-key')
   out=''
   if 'symbolic-ref' in args:out='main\n'
   if '--show-toplevel' in args:out=str(self.root/'blacksheep-storm')+'\n'
   return Mock(returncode=0,stdout=out)
  changes=[]
  with patch.object(self.p,'GitHub',return_value=client),patch.object(self.p.Path,'home',return_value=self.home),patch.object(self.p.subprocess,'run',side_effect=command):
   if wrong_owner:
    with self.assertRaisesRegex(ValueError,'owner does not match'):self.p.provision(self.config,self.data,lambda **kw:changes.append(kw))
    self.assertEqual(client.request.call_count,1);return
   updated=self.p.provision(self.config,self.data,lambda **kw:changes.append(kw))
  self.assertIn('blacksheep-storm',updated['projects']);self.assertEqual(updated['projects']['blacksheep-storm']['origin'],'git@github.com:BlackSheep-78/blacksheep-storm.git')
  self.assertTrue(client.request.call_args_list[1].args[2]['private']);self.assertFalse(client.request.call_args_list[2].args[2]['read_only']);self.assertTrue(changes[-1]['repository_registered']);self.assertNotIn('private-key',json.dumps(changes))

class RepositoryCloneTests(unittest.TestCase):
 setUp = RepositoryCreationTests.setUp
 def test_clone_rejects_paths_credentials_and_creation_options(self):
  for extra in ({'name':'../escape'},{'token':'secret'},{'private':True},{'description':'no'},{'path':'/srv/apps'}):
   with self.assertRaises(ValueError):self.p.validate(dict(self.data,action='clone_repository',**extra))
 def exercise_clone(self, environment='live', failure=None):
  config=json.loads(self.config.read_text());config.update(environment=environment,profile='deployment' if environment=='live' else 'authoring');self.config.write_text(json.dumps(config))
  client=Mock()
  def api(method,path,body=None):
   if path=='/user':return {'login':'BlackSheep-78'}
   if method=='GET':
    if failure=='missing':raise RuntimeError('GitHub GET returned HTTP 404')
    return {'full_name':'Other/repo' if failure=='identity' else 'BlackSheep-78/blacksheep-storm','permissions':{'admin':failure!='admin'}}
   return {}
  client.request.side_effect=api
  commands=[];changes=[]
  def command(args,**kw):
   commands.append(args)
   if args[0]=='ssh-keygen':
    key=Path(args[-1]);key.write_text('private-key');Path(str(key)+'.pub').write_text('ssh-ed25519 public-key')
   if 'clone' in args and failure=='clone':return Mock(returncode=1,stdout='')
   out=''
   if 'symbolic-ref' in args:out='main'
   if '--show-toplevel' in args:out=str(self.root/'blacksheep-storm')
   return Mock(returncode=0,stdout=out)
  with patch.object(self.p,'GitHub',return_value=client),patch.object(self.p.Path,'home',return_value=self.home),patch.object(self.p.subprocess,'run',side_effect=command):
   if failure:
    with self.assertRaises((ValueError,RuntimeError)):self.p.provision(self.config,dict(self.data,action='clone_repository'),lambda **kw:changes.append(kw))
    self.assertNotIn('blacksheep-storm',json.loads(self.config.read_text())['projects'])
    if failure!='clone':self.assertEqual(commands,[])
   else:
    result=self.p.provision(self.config,dict(self.data,action='clone_repository'),lambda **kw:changes.append(kw))
    self.assertIn('blacksheep-storm',result['projects'])
    self.assertEqual(self.config.stat().st_mode & 0o777,0o640)
    self.assertTrue(changes[-1]['repository_registered'])
    self.assertTrue(any(c.get('repository_cloned') for c in changes))
    self.assertFalse(any(c.get('repository_created') for c in changes))
    posts=[c for c in client.request.call_args_list if c.args[0]=='POST']
    self.assertEqual(len(posts),1);self.assertTrue(posts[0].args[1].endswith('/keys'))
    self.assertEqual(posts[0].args[2]['read_only'],environment=='live')
    self.assertIn('--'+environment+'--clone',next(c for c in commands if c[0]=='ssh-keygen')[-1])
    self.assertNotIn('private-key',json.dumps(changes))
 def test_clone_live_adds_read_only_key_without_creating_repository(self):self.exercise_clone()
 def test_clone_dev_adds_write_key(self):self.exercise_clone('dev')
 def test_missing_repository_leaves_no_key_or_registration(self):self.exercise_clone(failure='missing')
 def test_admin_permission_required_before_generating_key(self):self.exercise_clone(failure='admin')
 def test_unexpected_identity_rejected_before_key_generation(self):self.exercise_clone(failure='identity')
 def test_clone_failure_does_not_register_partial_checkout(self):self.exercise_clone(failure='clone')
 def test_clone_is_supported_in_both_profiles(self):
  self.assertIn('clone_repository',m.AUTHORING_ACTIONS)
  self.assertIn('clone_repository',m.DEPLOYMENT_ACTIONS)

class CloneDispatchTests(Fixture):
 def test_live_clone_uses_async_job_and_refreshes_registry(self):
  import repository_provision
  manager=self.managers['live'];manager.permissions=frozenset(m.DEPLOYMENT_ACTIONS);manager.registry_refresh=Mock()
  updated={'projects':{'blacksheep-core':{}}}
  def provision(path,data,checkpoint):
   self.assertEqual(path,manager.repo/'var/config/instance.json')
   self.assertEqual(data,{'action':'clone_repository','owner':'BlackSheep-78','name':'blacksheep-core'})
   checkpoint(repository_cloned=True,repository_registered=True)
   return updated
  with patch.object(repository_provision,'provision',side_effect=provision):
   job=self.wait('live','clone_repository',owner='BlackSheep-78',name='blacksheep-core')
  self.assertEqual(job['state'],'succeeded');self.assertTrue(job['repository_registered'])
  manager.registry_refresh.assert_called_once_with(updated)
  self.assertEqual(self.head('dev'),self.initial)
 def test_clone_rejected_for_non_bridge_project(self):
  manager=self.managers['live'];manager.config['project']='speakify'
  self.assertNotIn('clone_repository',manager.actions())
  with self.assertRaisesRegex(ValueError,'Bridge project'):
   manager.request({'action':'clone_repository','owner':'BlackSheep-78','name':'blacksheep-core'})
 def test_clone_rejects_peer_environment(self):
  with self.assertRaisesRegex(ValueError,'only environment'):
   self.managers['dev'].request({'action':'clone_repository','environment':'live','owner':'BlackSheep-78','name':'blacksheep-core'})


class GitHistoryTests(Fixture):
 def test_history_lists_commits_and_filters_path(self):
  manager=self.managers['dev']
  result=manager.request({'action':'git_history','limit':5})
  self.assertTrue(result['ok'])
  self.assertEqual(result['history'][0]['commit'],self.initial)
  self.assertEqual(len(result['history']),1)
  selected=manager.request({'action':'git_history','path':'install-bridge.sh','limit':5})
  self.assertEqual(selected['history'][0]['commit'],self.initial)
  missing=manager.request({'action':'git_history','path':'missing.txt'})
  self.assertEqual(missing['history'],[])
 def test_history_rejects_unsafe_arguments_and_live(self):
  manager=self.managers['dev']
  for args in ({'limit':0},{'limit':101},{'limit':True},{'path':'../etc/passwd'},{'path':'--all'},{'unexpected':'value'}):
   with self.subTest(args=args),self.assertRaises(ValueError):
    manager.request({'action':'git_history',**args})
  with self.assertRaisesRegex(ValueError,'DEV only'):
   self.managers['live'].request({'action':'git_history'})


class AcceptanceGateTests(Fixture):
 def test_acceptance_rejects_live_and_unreviewed_playbooks(self):
  with self.assertRaisesRegex(ValueError,'DEV only'):
   self.managers['live'].request({'action':'test','suite':'acceptance'})
  for value in ('all','../../etc/passwd','all-tests.json'):
   with self.subTest(playbook=value),self.assertRaisesRegex(ValueError,'reviewed acceptance playbook'):
    self.managers['dev'].request({'action':'test','suite':'acceptance','playbook':value})
 def test_acceptance_rejects_unapproved_arguments(self):
  with self.assertRaisesRegex(ValueError,'Unsupported acceptance'):
   self.managers['dev'].request({'action':'test','suite':'acceptance','include_live':True})

if __name__=='__main__':unittest.main()
