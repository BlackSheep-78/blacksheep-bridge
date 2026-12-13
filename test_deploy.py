import importlib.util
import io
import json
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

spec=importlib.util.spec_from_file_location('deploy',Path(__file__).parent/'services/deploy_manager.py')
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)

class Manager(m.Manager):
    def git_at(self,repo,*args):
        p=subprocess.run([shutil.which('git'),'-c','core.hooksPath=/dev/null','-C',str(repo),*args],capture_output=True,text=True)
        if p.returncode:raise RuntimeError(p.stderr)
        return p.stdout.strip()
    def health(self):return []
    def test_commit(self,job,commit):
        # Fixture repos contain a dummy installer, not an installed PHP application.
        self.validate()
        (self.state/('tested-blacksheep-bridge-'+commit+'.json')).write_text(json.dumps({'passed':True,'commit':commit}))

class Fixture(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name);self.origin=self.root/'origin.git';self.author=self.root/'author';self.dev=self.root/'dev';self.live=self.root/'live'
        self.cmd('git','init','--bare',str(self.origin));self.cmd('git','clone',str(self.origin),str(self.author))
        self.cmd('git','-C',str(self.author),'config','user.email','test@example.invalid');self.cmd('git','-C',str(self.author),'config','user.name','Test')
        self.initial=self.commit('initial','exit 0\n')
        for path in (self.dev,self.live):self.cmd('git','clone',str(self.origin),str(path))
        self.branch=self.cmd('git','-C',str(self.dev),'symbolic-ref','--short','HEAD')
        self.manager=Manager({'repository':str(self.dev),'live_repository':str(self.live),'origin':str(self.origin),'branch':self.branch,'project':'blacksheep-bridge'},self.root/'state')
    def cmd(self,*args):return subprocess.check_output(args,stderr=subprocess.STDOUT,text=True).strip()
    def head(self,path):return self.cmd('git','-C',str(path),'rev-parse','HEAD')
    def commit(self,message,script):
        (self.author/'install-bridge.sh').write_text(script)
        self.cmd('git','-C',str(self.author),'add','-A');self.cmd('git','-C',str(self.author),'commit','-m',message);self.cmd('git','-C',str(self.author),'push','origin','HEAD')
        return self.head(self.author)
    def wait(self,action,**kw):
        env='live' if action=='install' else 'dev'
        response=self.manager.request({'action':action,'environment':env,**kw})
        for _ in range(500):
            job=self.manager.request({'action':'status','job_id':response['job_id']})['job']
            if job['state'] not in ('running','queued'):return job
            time.sleep(.01)
        self.fail('Timed out')
    def prepare(self,script='echo Installed\n'):
        commit=self.commit('update',script);self.assertEqual(self.wait('pull')['state'],'succeeded')
        self.assertEqual(self.wait('test',commit=commit)['state'],'succeeded');return commit

class DeploymentTests(Fixture):
    def test_dev_pull_leaves_live_unchanged(self):
        commit=self.commit('update','echo New\n');job=self.wait('pull')
        self.assertEqual(job['state'],'succeeded');self.assertEqual(self.head(self.dev),commit);self.assertEqual(self.head(self.live),self.initial)
        self.assertEqual(job['environment'],'dev');self.assertTrue(all(e['file']=='services/deploy_manager.py' for e in job['trace']))
    def test_promotes_exact_tested_commit(self):
        commit=self.prepare();job=self.wait('install',commit=commit)
        self.assertEqual(job['state'],'succeeded');self.assertEqual(job['health_check'],'passed');self.assertEqual(self.head(self.live),commit)
        self.assertEqual(job['previous_live_commit'],self.initial);self.assertEqual(job['environment'],'live')
        self.assertIn('Installed',job['log_tail'])
    def test_untested_commit_cannot_change_live(self):
        commit=self.commit('update','exit 0\n# new\n');self.wait('pull');job=self.wait('install',commit=commit)
        self.assertEqual(job['state'],'failed');self.assertIn('successful dev test',job['error']);self.assertEqual(self.head(self.live),self.initial)
    def test_mismatched_commit_refused(self):
        self.assertEqual(self.wait('install',commit='0'*40)['state'],'failed');self.assertEqual(self.head(self.live),self.initial)
    def test_explicit_environments_required(self):
        for action,env in [('pull',None),('pull','live'),('test','live'),('install','dev')]:
            with self.assertRaises(ValueError):self.manager.request({'action':action,'environment':env,'commit':'a'*40})
    def test_dirty_dev_refused(self):
        (self.dev/'local').write_text('keep');self.assertEqual(self.wait('pull')['state'],'failed');self.assertEqual((self.dev/'local').read_text(),'keep')
    def test_dirty_live_refused(self):
        commit=self.prepare();(self.live/'local').write_text('keep');job=self.wait('install',commit=commit)
        self.assertEqual(job['state'],'failed');self.assertEqual(self.head(self.live),self.initial)
    def test_origin_mismatch_refused(self):
        self.manager.config['origin']='invalid';self.assertEqual(self.wait('pull')['state'],'failed')
    def test_worker_updates_require_manual_bootstrap(self):
        (self.author/'services').mkdir();(self.author/'services/deploy_manager.py').write_text('# changed worker\n')
        commit=self.prepare();job=self.wait('install',commit=commit)
        self.assertEqual(job['state'],'failed');self.assertIn('manual SSH',job['error']);self.assertEqual(self.head(self.live),self.initial)
    def test_installer_failure_rolls_back_source_and_runtime_data_survives(self):
        commit=self.prepare('echo Failed\nexit 7\n');(self.live/'var').mkdir();(self.live/'var/state').write_text('preserve')
        # Match the real repository's ignored runtime folder.
        info=self.live/'.git/info/exclude';info.write_text(info.read_text()+'\n/var/\n')
        job=self.wait('install',commit=commit)
        self.assertEqual(job['state'],'failed');self.assertEqual(job['rollback'],'succeeded');self.assertEqual(self.head(self.live),self.initial)
        self.assertEqual((self.live/'var/state').read_text(),'preserve')
    def test_health_failure_rolls_back(self):
        commit=self.prepare();calls=[]
        def health():
            calls.append(1)
            if len(calls)==1:raise RuntimeError('Health failed')
        self.manager.health=health;job=self.wait('install',commit=commit)
        self.assertEqual(job['state'],'failed');self.assertEqual(job['rollback'],'succeeded');self.assertEqual(self.head(self.live),self.initial)
    def test_next_job_accepted_after_terminal_status(self):
        save=self.manager.save
        def delayed_save(job):
            save(job)
            if job.get('state') == 'succeeded':
                # Give the polling client time to observe the terminal record before save returns.
                time.sleep(.05)
        self.manager.save=delayed_save
        job=self.wait('pull')
        self.assertEqual(job['state'],'succeeded')
        self.assertEqual(self.wait('test',commit=job['commit'])['state'],'succeeded')

    def test_concurrent_job_refused(self):
        self.manager.active='busy'
        with self.assertRaises(ValueError):self.manager.request({'action':'pull','environment':'dev'})
    def test_invalid_requests(self):
        for request in ({'action':'shell'},{'action':'install','environment':'live','commit':'HEAD'},{'action':'status','job_id':'../../file'}):
            with self.assertRaises(ValueError):self.manager.request(request)
    def test_restart_marks_jobs_interrupted(self):
        job={'job_id':'a'*32,'state':'running'};self.manager.save(job);self.manager.recover()
        self.assertEqual(json.loads((self.manager.state/('a'*32+'.json')).read_text())['state'],'interrupted')
    def test_self_reported_installer_event(self):
        commit=self.prepare('echo \'BRIDGE_TRACE {"file":"install-bridge.sh","step":"installer_started","ok":true}\'\n')
        job=self.wait('install',commit=commit);self.assertEqual(job['state'],'succeeded')
        self.assertIn('install-bridge.sh',[e['file'] for e in job['trace']])
    def test_real_test_runner_records_receipt_only_after_success(self):
        job={'job_id':'b'*32};commit=self.head(self.dev)
        with patch.object(m.subprocess,'run',return_value=Mock(returncode=0)) as run:
            with patch.object(self.manager,'validate'),patch.object(self.manager,'git',return_value=commit):
                m.Manager.test_commit(self.manager,job,commit)
            self.assertEqual(run.call_count,5)
            self.assertFalse(any('setup-environments.sh' in arg for call in run.call_args_list for arg in call.args[0]))
            self.assertTrue(all(call.kwargs['cwd']==str(self.dev) for call in run.call_args_list))
        self.assertTrue((self.manager.state/('tested-blacksheep-bridge-'+commit+'.json')).exists())
    def test_failed_tests_do_not_create_receipt(self):
        with patch.object(m.subprocess,'run',return_value=Mock(returncode=1)):
            with self.assertRaises(RuntimeError):m.Manager.test_commit(self.manager,{'job_id':'c'*32},self.initial)
        self.assertFalse((self.manager.state/('tested-blacksheep-bridge-'+self.initial+'.json')).exists())

class RegistryTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)
        self.dev=self.root/'dev';self.live=self.root/'apps'
        self.config={'schema_version':2,'projects':{n:{'repository':str(self.dev/n),'live_repository':str(self.live/n),'origin':'https://example.invalid/'+n,'branch':'main'} for n in ('blacksheep-bridge','blacksheep-systems','speakify')}}
    def registry(self):return m.Registry(self.config,self.root/'jobs',self.dev,self.live)
    def test_lists_pairs_without_credentials(self):
        result=self.registry().request({'action':'projects'});self.assertEqual(len(result['projects']),3)
        self.assertNotIn('origin',json.dumps(result));self.assertNotIn(str(self.root),json.dumps(result))
    def test_path_escape_refused(self):
        self.config['projects']['speakify']['repository']='/tmp/outside'
        with self.assertRaises(ValueError):self.registry()
    def test_equal_roots_refused(self):
        with self.assertRaises(ValueError):m.Registry(self.config,self.root/'jobs',self.dev,self.dev)
    def test_other_project_installs_refused(self):
        with self.assertRaises(ValueError):self.registry().request({'action':'install','project':'speakify','environment':'live','commit':'a'*40})
    def test_unknown_project_refused(self):
        with self.assertRaises(ValueError):self.registry().request({'action':'pull','project':'../secrets','environment':'dev'})

class HandlerTests(unittest.TestCase):
    def test_diagnostic_trace_and_command(self):
        spec=importlib.util.spec_from_file_location('diagnostic',Path(__file__).parent/'services/diagnostic_service.py')
        diag=importlib.util.module_from_spec(spec);spec.loader.exec_module(diag)
        handler=diag.Handler.__new__(diag.Handler);handler.request=Mock();handler.rfile=io.BytesIO(b'{"operation":"command","command":"whoami"}\n');handler.wfile=io.BytesIO();handler.handle()
        result=json.loads(handler.wfile.getvalue());self.assertTrue(result['ok']);self.assertEqual(result['trace'][0]['file'],'services/diagnostic_service.py')
    def test_worker_error_has_trace(self):
        handler=m.Handler.__new__(m.Handler);handler.request=Mock();handler.server=Mock();handler.server.manager.request.side_effect=ValueError('Rejected')
        handler.rfile=io.BytesIO(b'{"action":"projects"}\n');handler.wfile=io.BytesIO();handler.handle()
        result=json.loads(handler.wfile.getvalue());self.assertFalse(result['ok']);self.assertFalse(result['trace'][-1]['ok'])

if __name__=='__main__':unittest.main()
