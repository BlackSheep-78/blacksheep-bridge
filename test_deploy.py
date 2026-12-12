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
