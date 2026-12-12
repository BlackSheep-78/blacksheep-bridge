import importlib.util
import json
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

spec=importlib.util.spec_from_file_location('deploy', Path(__file__).parent / 'services' / 'deploy_manager.py')
m=importlib.util.module_from_spec(spec); spec.loader.exec_module(m)

class Manager(m.Manager):
    def git(self,*args):
        p=subprocess.run([shutil.which('git'),'-c','core.hooksPath=/dev/null','-C',str(self.repo),*args],capture_output=True,text=True)
        if p.returncode: raise RuntimeError(p.stderr)
        return p.stdout.strip()
    def health(self): pass

class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.base=Path(self.tmp.name)
        self.origin=self.base/'origin.git'; self.repo=self.base/'server'; self.author=self.base/'author'
        self.cmd('git','init','--bare',str(self.origin))
        self.cmd('git','clone',str(self.origin),str(self.author))
        self.cmd('git','-C',str(self.author),'config','user.email','test@example.invalid')
        self.cmd('git','-C',str(self.author),'config','user.name','Test')
        self.commit('initial', 'exit 0\n')
        self.cmd('git','clone',str(self.origin),str(self.repo))
        branch=self.cmd('git','-C',str(self.repo),'symbolic-ref','--short','HEAD')
        self.manager=Manager({'repository':str(self.repo),'origin':str(self.origin),'branch':branch},self.base/'state')
    def cmd(self,*args):
        return subprocess.check_output(args,stderr=subprocess.STDOUT,text=True).strip()
    def commit(self,label,script):
        (self.author/'install-bridge.sh').write_text(script)
        self.cmd('git','-C',str(self.author),'add','install-bridge.sh')
        self.cmd('git','-C',str(self.author),'commit','-m',label)
        self.cmd('git','-C',str(self.author),'push','origin','HEAD')
        return self.cmd('git','-C',str(self.author),'rev-parse','HEAD')
    def wait(self,action,**kw):
        r=self.manager.request({'action':action,**kw})
        for _ in range(500):
            job=self.manager.request({'action':'status','job_id':r['job_id']})['job']
            if job['state'] in ('succeeded','failed'): return job
            time.sleep(.01)
        self.fail('Timed out')
    def test_pull_install_and_status(self):
        commit=self.commit('update','echo Installed\n')
        job=self.wait('pull'); self.assertEqual(job['state'],'succeeded'); self.assertEqual(job['commit'],commit)
        job=self.wait('install',commit=commit)
        self.assertEqual(job['state'],'succeeded'); self.assertEqual(job['health_check'],'passed')
        self.assertIn('Installed',job['log_tail'])
    def test_commit_mismatch_rejected(self):
        job=self.wait('install',commit='0'*40)
        self.assertEqual(job['state'],'failed'); self.assertNotIn('installer_exit_code',job)
    def test_dirty_checkout_rejected(self):
        (self.repo/'untracked').write_text('x')
        self.assertEqual(self.wait('pull')['state'],'failed')
    def test_failed_installer_reported(self):
        commit=self.commit('failure','echo Failed\nexit 7\n'); self.wait('pull')
        job=self.wait('install',commit=commit)
        self.assertEqual(job['state'],'failed'); self.assertEqual(job['installer_exit_code'],7)
    def test_invalid_requests(self):
        for data in ({'action':'shell'},{'action':'install','commit':'HEAD'},{'action':'status','job_id':'../../etc/passwd'}):
            with self.assertRaises(ValueError): self.manager.request(data)
    def test_wrong_origin_rejected(self):
        self.manager.config['origin']='https://example.invalid/other.git'
        self.assertEqual(self.wait('pull')['state'],'failed')
    def test_concurrent_job_rejected(self):
        self.manager.active='busy'
        with self.assertRaises(ValueError): self.manager.request({'action':'pull'})
    def test_divergence_refused(self):
        self.cmd('git','-C',str(self.repo),'config','user.email','server@example.invalid')
        self.cmd('git','-C',str(self.repo),'config','user.name','Server')
        (self.repo/'local').write_text('local')
        self.cmd('git','-C',str(self.repo),'add','local')
        self.cmd('git','-C',str(self.repo),'commit','-m','server commit')
        self.commit('remote update','echo update\n')
        self.assertEqual(self.wait('pull')['state'],'failed')
    def test_health_failure_reported(self):
        commit=self.manager.git('rev-parse','HEAD')
        def fail(): raise RuntimeError('Health check failed')
        self.manager.health=fail
        self.assertEqual(self.wait('install',commit=commit)['state'],'failed')
    def test_restart_marks_job_interrupted(self):
        job={'job_id':'a'*32,'state':'running'}; self.manager.save(job); self.manager.recover()
        self.assertEqual(json.loads((self.manager.state/('a'*32+'.json')).read_text())['state'],'interrupted')

if __name__=='__main__': unittest.main()

class RegistryTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.config={'projects':{name:{'repository':str(self.root/name),'origin':'https://example.invalid/'+name+'.git','branch':'main'} for name in ('blacksheep-bridge','blacksheep-systems','speakify')}}
        self.registry=m.Registry(self.config,self.root/'jobs',root=self.root)

    def test_lists_three_projects_without_credentials_or_paths(self):
        result=self.registry.request({'action':'projects'})
        self.assertEqual(len(result['projects']),3)
        self.assertNotIn('origin',json.dumps(result))
        self.assertNotIn(str(self.root),json.dumps(result))
        self.assertEqual(result['projects'][2]['actions'],['pull','status'])

    def test_unknown_and_path_projects_rejected(self):
        for project in ('../secrets','secrets','/root/projects',[],None):
            with self.assertRaises(ValueError):self.registry.request({'action':'pull','project':project})

    def test_nonbridge_install_rejected(self):
        with self.assertRaises(ValueError):self.registry.request({'action':'install','project':'speakify','commit':'a'*40})

    def test_selects_correct_manager_and_retains_default(self):
        from unittest.mock import Mock
        bridge=Mock();bridge.request.return_value={'ok':True,'job_id':'x'}
        other=Mock();other.request.return_value={'ok':True,'job_id':'y'}
        self.registry.managers={'blacksheep-bridge':bridge,'speakify':other}
        self.assertEqual(self.registry.request({'action':'pull'})['project'],'blacksheep-bridge')
        self.assertEqual(self.registry.request({'action':'pull','project':'speakify'})['job_id'],'y')
        other.request.assert_called_once_with({'action':'pull','project':'speakify'})

    def test_mismatched_job_project_rejected(self):
        from unittest.mock import Mock
        manager=Mock();manager.request.return_value={'ok':True,'job':{'project':'blacksheep-bridge'}}
        self.registry.managers['speakify']=manager
        with self.assertRaises(ValueError):self.registry.request({'action':'status','project':'speakify','job_id':'a'*32})

    def test_outside_root_registry_rejected(self):
        self.config['projects']['speakify']['repository']='/tmp/outside'
        with self.assertRaises(ValueError):m.Registry(self.config,self.root/'jobs',root=self.root)
