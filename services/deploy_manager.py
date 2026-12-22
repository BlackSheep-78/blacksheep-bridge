#!/usr/bin/env python3
"""Fixed-repository asynchronous deployment service. Root-owned configuration only."""
import fcntl
import json
import os
import re
import signal
import shutil
import socketserver
import subprocess
import threading
import time
import uuid
from pathlib import Path
import sys
import hashlib
import contextlib
sys.path.insert(0, str(Path(__file__).resolve().parent))
from file_access import Files, parts, MAX_REQUEST_BYTES

AUTHORING_ACTIONS = ('https_activate','clone_repository','create_repository','projects','status','pull','test','install','list','scan','read','search','write','mkdir','rename','delete','git_status','git_history','diff','commit','push','service_control')
DEPLOYMENT_ACTIONS = ('https_activate','clone_repository','projects','status','pull','install')
FILE_ACTIONS = ('list','scan','read','search','write','mkdir','rename','delete')

def trace_event(step, ok=True, file='services/deploy_manager.py'):
    return {'file': file, 'step': step, 'ok': ok}

class Manager:
    def __init__(self, config, state, recover=True):
        self.config = config
        self.repo = Path(config['repository']).resolve()
        self.environment = config['environment']
        self.permissions = frozenset(config['permissions'])
        self.worker_revision = self.git_at(self.repo, 'rev-parse', 'HEAD') if (self.repo / '.git').exists() else None
        self.state = Path(state)
        self.state.mkdir(parents=True, exist_ok=True)
        self.guard = threading.Lock()
        self.active = None
        self.acceptance_active = None
        if recover:
            self.recover()

    def recover(self):
        for p in self.state.glob('*.json'):
            data = json.loads(p.read_text())
            if data.get('state') in ('queued', 'running') and data.get('external_worker_update'):
                self.recover_worker_update(data)
            elif data.get('state') in ('queued', 'running'):
                data.update(state='interrupted', error='Deployment manager restarted; inspect before retrying')
                self.save(data)

    def recover_worker_update(self, job):
        unit = job.get('updater_unit', '')
        expected = 'blacksheep-update-' + job.get('environment', '') + '-' + job['job_id']
        if unit != expected:
            return
        probe = subprocess.run(['systemctl', 'is-active', '--quiet', unit],
                               stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                               stderr=subprocess.DEVNULL, timeout=10)
        if probe.returncode:
            # Re-read: the updater may have published completion during the probe.
            latest = json.loads((self.state / (job['job_id'] + '.json')).read_text())
            if latest.get('state') in ('queued', 'running'):
                latest.update(state='interrupted', error='Independent worker updater stopped; inspect log_tail', finished_at=time.time())
                self.save(latest)
            marker = self.state / 'worker-update.pending'
            if marker.exists() and marker.read_text() == job['job_id']:
                marker.unlink()

    def save(self, data):
        target = self.state / (data['job_id'] + '.json')
        temp = target.with_suffix('.tmp')
        temp.write_text(json.dumps(data))
        temp.replace(target)

    def git_at(self, repo, *args):
        env = dict(os.environ, GIT_TERMINAL_PROMPT='0', GIT_CONFIG_NOSYSTEM='1')
        p = subprocess.run([shutil.which('git') or '/usr/bin/git', '--literal-pathspecs', '-c', 'core.hooksPath=/dev/null', '-c', 'core.fsmonitor=false', '-c', 'commit.gpgsign=false', '-C', str(repo), *args],
                           stdin=subprocess.DEVNULL, capture_output=True, text=True, errors='replace', timeout=90, env=env)
        if p.returncode:
            raise RuntimeError(p.stderr[-2000:] or 'Git command failed')
        return p.stdout.strip()

    def git(self, *args):
        return self.git_at(self.repo, *args)

    def validate_at(self, repo, clean=True):
        if repo.is_symlink() or self.git_at(repo, 'rev-parse', '--show-toplevel') != str(repo):
            raise ValueError('Configured directory is not an independent repository root')
        if self.git_at(repo, 'remote', 'get-url', 'origin') != self.config['origin']:
            raise ValueError('Repository origin does not match configured origin')
        if self.git_at(repo, 'symbolic-ref', '--short', 'HEAD') != self.config['branch']:
            raise ValueError('Repository is on a different branch')
        if clean and self.git_at(repo, 'status', '--porcelain'):
            raise ValueError('Repository has local changes; update refused')

    def validate(self):
        self.validate_at(self.repo)

    def execute_installer(self, job, repo):
        installer_path = self.config.get('installer')
        if not installer_path: raise ValueError('No installer configured for this project')
        parts(installer_path)
        installer = repo / installer_path
        # Every parent must remain inside this checkout without symlinks.
        with Files(repo).parent(installer_path): pass
        if installer.is_symlink() or not installer.is_file():
            raise ValueError('Expected install-bridge.sh is missing or is a symlink')
        with (self.state / (job['job_id'] + '.log')).open('ab') as log:
            proc = subprocess.Popen(['/bin/bash', str(installer)], cwd=str(repo),
                stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
            job['trace'].append(trace_event('installer_process_started'))
            self.save(job)
            try:
                proc.wait(timeout=600)
            except subprocess.TimeoutExpired:
                os.killpg(proc.pid, signal.SIGTERM)
                try:
                    proc.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    os.killpg(proc.pid, signal.SIGKILL); proc.wait()
                raise RuntimeError('Installer timed out')
        job['installer_exit_code'] = proc.returncode
        if proc.returncode:
            raise RuntimeError('Installer failed; inspect log_tail')

    def dev_test_worktree_allowed(self):
        """Repository-owned DEV test policy; never relax install/push safeguards."""
        if self.environment != 'dev':
            return False
        policy_file = self.repo / 'bridge-workflow.json'
        if policy_file.is_symlink() or not policy_file.is_file():
            return False
        policy = json.loads(policy_file.read_text())
        return policy.get('dev_testing', {}).get('allow_uncommitted_worktree') is True

    def repository_playbook_entry(self):
        """Discover the fixed DEV entry point independently of test manifests."""
        if self.environment != 'dev':
            return None
        entry = self.repo / 'play.py'
        if entry.is_symlink() or not entry.is_file() or entry.resolve().parent != self.repo.resolve():
            return None
        return entry

    def run_repository_playbook(self, job, commit):
        """Run repository-owned DEV playbook without deployment receipts."""
        if self.environment != 'dev':
            raise ValueError('Playbook execution is DEV only')
        entry = self.repository_playbook_entry()
        if entry is None:
            raise ValueError('Repository has no safe root play.py')
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE='1')
        with (self.state / (job['job_id'] + '.log')).open('ab') as log:
            proc = subprocess.run(['/usr/bin/python3', str(entry), '--all'], cwd=str(self.repo),
                                  env=env, stdin=subprocess.DEVNULL, stdout=log,
                                  stderr=subprocess.STDOUT, timeout=180, check=False)
        job['playbook_exit_code'] = proc.returncode
        job['commit'] = commit
        if proc.returncode:
            raise RuntimeError('Playbook failed; inspect log_tail')

    def test_commit(self, job, commit, worktree=False):
        # Tests execute only from this instance checkout; installers are not invoked.
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE='1')
        commands = self.config.get('test_commands')
        if commands == []:
            from repository_tests import approved_test_commands
            commands = approved_test_commands(self.repo)
        if commands is None: commands = [
            ['/usr/bin/python3', '-m', 'unittest', '-q', 'test_deploy.py', 'test_files.py', 'test_rename_delete.py', 'test_playbook_discovery.py'],
            ['/usr/bin/php', '-l', 'public/index.php'],
            ['/usr/bin/php', '-l', 'templates/response.php'],
            *([
                '/bin/bash', '-n', script
            ] for script in ('install-bridge.sh', 'install-deploy.sh')),
        ]
        with (self.state / (job['job_id'] + '.log')).open('ab') as log:
            for command in commands:
                proc = subprocess.run(command, cwd=str(self.repo), env=env, stdin=subprocess.DEVNULL,
                    stdout=log, stderr=subprocess.STDOUT, timeout=180)
                if proc.returncode:
                    raise RuntimeError('Instance tests failed; inspect log_tail')
        self.validate_at(self.repo, clean=not worktree)
        if self.git('rev-parse', 'HEAD') != commit:
            raise ValueError('Instance commit changed during tests')
        if worktree:
            job['tests'] = 'passed_uncommitted_worktree'
            job['commit'] = commit
            return  # Never issue a deployment receipt for an uncommitted worktree.
        receipt = self.state / ('tested-' + self.config.get('project', 'blacksheep-bridge') + '-' + commit + '.json')
        temp = receipt.with_suffix('.tmp')
        temp.write_text(json.dumps({'commit': commit, 'passed': True, 'job_id': job['job_id']}))
        temp.replace(receipt)

    def validate_worktree_sources(self, job, commit):
        """Read-only syntax preflight for an uncommitted Storm DEV checkout.

        This is not a successful committed test and never issues an install receipt.
        """
        if self.environment != 'dev' or self.config.get('project') != 'blacksheep-storm':
            raise ValueError('Worktree preflight is limited to Storm DEV')
        import ast
        import hashlib
        import subprocess
        paths = ('install.sh', 'deploy/check-dev-https.py',
                 'tests/acceptance/test_https.py', 'tests/acceptance/test_bucket.py')
        before = {}
        for name in paths:
            with Files(self.repo).parent(name):
                file = self.repo / name
                if file.is_symlink() or not file.is_file():
                    raise ValueError('Missing or redirected preflight source: ' + name)
                before[name] = hashlib.sha256(file.read_bytes()).hexdigest()
        if self.git('rev-parse', 'HEAD') != commit:
            raise ValueError('HEAD changed before preflight')
        with (self.state / (job['job_id'] + '.log')).open('ab') as log:
            check = subprocess.run(['/bin/bash', '-n', str(self.repo / 'install.sh')],
                                   cwd=str(self.repo), stdin=subprocess.DEVNULL,
                                   stdout=log, stderr=subprocess.STDOUT, timeout=30)
            if check.returncode:
                raise RuntimeError('Installer syntax preflight failed')
            for name in paths[1:]:
                ast.parse((self.repo / name).read_text(encoding='utf-8'), filename=name)
        after = {name: hashlib.sha256((self.repo / name).read_bytes()).hexdigest()
                 for name in paths}
        if before != after or self.git('rev-parse', 'HEAD') != commit:
            raise ValueError('Sources changed during preflight')
        job.update(commit=commit, preflight='passed', file_sha256=after)
        job['trace'].append(trace_event('worktree_syntax_preflight_passed'))

    def install(self, job, commit):
        receipt = self.state / ('tested-' + self.config.get('project', 'blacksheep-bridge') + '-' + commit + '.json')
        commands = self.config.get('test_commands')
        manifest = self.repo / 'bridge-tests.json'
        manifest_configured = commands == [] and (manifest.exists() or manifest.is_symlink())
        if manifest_configured:
            # A configured manifest must be valid; it is not an exemption from testing.
            from repository_tests import approved_test_commands
            approved_test_commands(self.repo)
        if commands is None or bool(commands) or manifest_configured:
            valid_receipt = False
            if receipt.is_file() and not receipt.is_symlink():
                try:
                    recorded = json.loads(receipt.read_text())
                    valid_receipt = (isinstance(recorded, dict) and recorded.get('commit') == commit
                                     and recorded.get('passed') is True)
                except (OSError, ValueError):
                    pass
            if not valid_receipt:
                if self.config.get('auto_test_install'):
                    self.test_commit(job, commit)
                else:
                    raise ValueError('Run a successful local test job for this exact commit before installation')
        # A successful Bridge install must agree with the reported running revision.
        # New runtime dependencies cannot be reliably enumerated in a file allowlist.
        if self.config.get('project', 'blacksheep-bridge') == 'blacksheep-bridge' and self.worker_revision != commit:
            self.start_worker_update(job)
            return
        self.execute_installer(job, self.repo)
        health_trace = self.health() if self.config.get('project', 'blacksheep-bridge') == 'blacksheep-bridge' else []
        if isinstance(health_trace, list): job['trace'].extend(health_trace)
        job.update(health_check='passed' if self.config.get('project','blacksheep-bridge')=='blacksheep-bridge' else 'not_configured', commit=commit)

    def start_worker_update(self, job):
        if self.config.get('project', 'blacksheep-bridge') != 'blacksheep-bridge':
            raise ValueError('Only Bridge can refresh this instance worker')
        helper = self.repo / 'services/worker_update.py'
        with Files(self.repo).parent('services/worker_update.py'):
            if helper.is_symlink() or not helper.is_file():
                raise ValueError('Worker updater is missing; manual bootstrap is required once')
        marker = self.state / 'worker-update.pending'
        with marker.open('x') as pending:
            pending.write(job['job_id'])
        job.update(external_worker_update=True, state='running',
                   updater_unit='blacksheep-update-' + self.environment + '-' + job['job_id'])
        self.save(job)
        try:
            subprocess.run(['systemd-run', '--quiet', '--collect', '--unit=' + job['updater_unit'],
                            '--property=Type=exec', '--property=RuntimeMaxSec=960',
                            sys.executable, str(helper), '--config', str(self.repo / 'var/config/instance.json'),
                            '--job-id', job['job_id']], check=True, timeout=30,
                           stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        except Exception:
            marker.unlink()
            job.pop('external_worker_update', None)
            raise

    def discover_installer(self):
        # A registered application can introduce its fixed installer in a commit.
        # No client-provided path or shell command is accepted.
        if self.config.get('project', 'blacksheep-bridge') == 'blacksheep-bridge':
            return
        script = self.repo / 'install.sh'
        if not self.config.get('installer') and script.is_file() and not script.is_symlink():
            self.config['installer'] = 'install.sh'

    def actions(self):
        self.discover_installer()
        actions = set(self.permissions) - {'projects'}
        if self.config.get('project', 'blacksheep-bridge') != 'blacksheep-bridge': actions.difference_update({'create_repository', 'clone_repository'})
        if not self.config.get('installer'): actions.discard('install')
        # A DEV playbook is an independent, already-authorized test suite.
        # Its repository owns the orchestration; do not require a Bridge test manifest.
        if ('test' in actions and self.repository_playbook_entry() is None
                and self.config.get('test_commands') == []
                and not (self.repo / 'bridge-tests.json').is_file()):
            actions.discard('test')
        return sorted(actions)

    def snapshot(self, paths=None):
        self.validate_at(self.repo, clean=False)
        if paths is None: raise ValueError('Select explicit paths for diff review; git_status lists current changes')
        if paths is not None:
            if not isinstance(paths, list) or not paths or len(paths)>100 or any(not isinstance(p,str) for p in paths):
                raise ValueError('paths must contain 1..100 individual source files')
            paths = sorted(set(paths))
            for path in paths:
                parts(path)
                with Files(self.repo).parent(path) as (parent, name):
                    import stat
                    try: info=os.stat(name,dir_fd=parent,follow_symlinks=False)
                    except FileNotFoundError: continue
                    if not stat.S_ISREG(info.st_mode) or info.st_nlink!=1: raise ValueError('Select regular source files only')
        suffix = [] if paths is None else paths
        status = self.git('status','--porcelain=v1','-z','--',*suffix)
        unstaged = self.git('diff','--no-ext-diff','--no-textconv','--binary','--',*suffix)
        staged = self.git('diff','--cached','--no-ext-diff','--no-textconv','--binary','--',*suffix)
        untracked = [p for p in self.git('ls-files','--others','--exclude-standard','-z','--',*suffix).split('\0') if p]
        if len(untracked)>100: raise ValueError('Too many untracked files; supply explicit paths')
        hashes={p:hashlib.sha256(Files(self.repo).raw(p)).hexdigest() for p in untracked}
        versions={}; blobs={}
        if paths is not None:
            for path in paths:
                try: contents=Files(self.repo).raw(path)
                except FileNotFoundError: versions[path]=None;blobs[path]=None;continue
                versions[path]=hashlib.sha256(contents).hexdigest()
                blobs[path]=hashlib.sha1(b'blob '+str(len(contents)).encode()+b'\0'+contents).hexdigest()
            if unstaged!=self.git('diff','--no-ext-diff','--no-textconv','--binary','--',*paths) or staged!=self.git('diff','--cached','--no-ext-diff','--no-textconv','--binary','--',*paths):
                raise ValueError('Files changed during review; request diff again')
        head=self.git('rev-parse','HEAD')
        payload={'head':head,'paths':paths,'status':status,'unstaged':unstaged,'staged':staged,'untracked':hashes,'file_versions':versions}
        digest=hashlib.sha256(json.dumps(payload,sort_keys=True).encode()).hexdigest()
        return {'head':head,'paths':paths,'snapshot':digest,'status':status,
                'unstaged':unstaged[:100000],'staged':staged[:100000],'untracked':list(hashes),
                'truncated':len(unstaged)>100000 or len(staged)>100000,'file_versions':versions,'file_blobs':blobs}

    def commit_files(self, job):
        request=job['parameters']; paths=request['paths']
        review=self.snapshot(paths)
        if review['head']!=request['expected_head'] or review['snapshot']!=request['expected_snapshot']:
            raise ValueError('Git review is stale; request diff again before committing')
        if review['truncated']: raise ValueError('Diff too large; select fewer files for review')
        prior=[p for p in self.git('diff','--cached','--name-only','-z').split('\0') if p]
        if any(p not in paths for p in prior): raise ValueError('Other staged files exist; commit refused')
        author=request.get('author')
        if author is not None and (not isinstance(author,dict) or not all(isinstance(author.get(k),str) and author[k] and len(author[k])<=200 and not any(ord(c)<32 for c in author[k]) for k in ('name','email'))):
            raise ValueError('Invalid optional Git author override')
        # Force-stage only explicitly reviewed, ordinary files; never directories or symlinks.
        for path in paths:
            parts(path)
            target = self.repo / path
            if target.is_symlink():
                raise ValueError('Commit path must not be a symlink: ' + path)
            if not target.is_file():
                if target.exists() or review['file_blobs'].get(path) is not None:
                    raise ValueError('Commit path must be a regular file or reviewed deletion: ' + path)
                entries = [e for e in self.git('ls-files','--stage','-z','--',path).split('\0') if e]
                if len(entries) != 1 or not entries[0].startswith(('100644 ', '100755 ')):
                    raise ValueError('Deleted commit path must be a tracked regular file: ' + path)
        self.git('add','-f','-A','--',*paths)
        staged=[p for p in self.git('diff','--cached','--name-only','-z').split('\0') if p]
        for path in staged: parts(path)
        if any(p not in paths for p in staged): raise ValueError('Unexpected staged paths; commit refused')
        if not staged: raise ValueError('No changes to commit')
        index={}
        for entry in self.git('ls-files','--stage','-z','--',*paths).split('\0'):
            if not entry: continue
            metadata,path=entry.split('\t',1);mode,blob,stage=metadata.split()
            if stage!='0' or mode not in ('100644','100755'): raise ValueError('Unmerged or special index entry; commit refused')
            index[path]=blob
        if any(index.get(path)!=review['file_blobs'][path] for path in paths):
            raise ValueError('Files changed while staging; commit refused, inspect diff')
        if self.git('rev-parse','HEAD')!=request['expected_head']: raise ValueError('HEAD changed before commit')
        if author:
            self.git('-c','user.name='+author['name'],'-c','user.email='+author['email'],
                     'commit','-m',request['message'])
        else:
            self.git('commit','-m',request['message'])
        job['commit']=self.git('rev-parse','HEAD')

    def acceptance_request(self, data):
        """Run the reviewed DEV acceptance playbook with bounded, read-only status."""
        if self.environment != 'dev' or self.config.get('project') != 'blacksheep-bridge':
            raise ValueError('Acceptance tests are Bridge DEV only')
        if set(data) - {'action','suite','project','environment','playbook','dry_run'}:
            raise ValueError('Unsupported acceptance arguments')
        if data.get('playbook','acceptance') != 'acceptance':
            raise ValueError('Only the reviewed acceptance playbook is allowed')
        if type(data.get('dry_run',False)) is not bool:
            raise ValueError('dry_run must be boolean')
        root=self.repo/'testing'
        for name in ('play.py','test-manifest.json','playbooks/acceptance.json'):
            with Files(root).parent(name):
                if not (root/name).is_file() or (root/name).is_symlink():
                    raise ValueError('Missing acceptance runner source: '+name)
        with self.guard:
            if self.active or self.acceptance_active:
                raise ValueError('Another job is running')
            self.validate_at(self.repo,clean=True)
            job={'trace':[trace_event('acceptance_queued')], 'job_id':uuid.uuid4().hex,
                 'project':'blacksheep-bridge','action':'test','suite':'acceptance',
                 'environment':'dev','state':'queued','created_at':time.time(),
                 'commit':self.git('rev-parse','HEAD'),'playbook':'acceptance',
                 'dry_run':data.get('dry_run',False)}
            self.save(job)
            self.acceptance_active=job['job_id']
            threading.Thread(target=self.run_acceptance,args=(job,),daemon=True).start()
            return {'ok':True,'job_id':job['job_id'],'state':'queued','suite':'acceptance'}

    def run_acceptance(self,job):
        try:
            with (self.state/'acceptance.lock').open('a') as lock:
                fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
                job.update(state='running',started_at=time.time())
                self.save(job)
                command=[sys.executable,'-u',str(self.repo/'testing'/'play.py'),
                         '--playbook','acceptance','--host','dev']
                if job['dry_run']: command.append('--dry-run')
                env=dict(os.environ,PYTHONDONTWRITEBYTECODE='1',PYTHONUNBUFFERED='1')
                with (self.state/(job['job_id']+'.log')).open('wb') as log:
                    proc=subprocess.Popen(command,cwd=str(self.repo),env=env,
                        stdin=subprocess.DEVNULL,stdout=log,stderr=subprocess.STDOUT,
                        start_new_session=True)
                    try: code=proc.wait(timeout=3600)
                    except subprocess.TimeoutExpired:
                        os.killpg(proc.pid,signal.SIGKILL);proc.wait()
                        raise RuntimeError('Acceptance run exceeded one hour')
                job['exit_code']=code
                job['commit_after']=self.git('rev-parse','HEAD')
                if job['commit_after']!=job['commit']:
                    raise RuntimeError('Repository commit changed during acceptance')
                job['state']='succeeded' if code==0 else 'failed'
        except Exception as error:
            job.update(state='failed',error=str(error)[:2000])
        finally:
            job['finished_at']=time.time()
            job.setdefault('trace',[]).append(trace_event('acceptance_finished',job.get('state')=='succeeded'))
            with self.guard:
                try: self.save(job)
                finally: self.acceptance_active=None

    def request(self, data):
        if data.get('environment') is not None and data['environment'] != self.environment:
            raise ValueError('This instance serves only environment=' + self.environment)
        op = data.get('action')
        if op not in self.permissions: raise ValueError('Action is not permitted by this instance configuration')
        if op in ('https_activate', 'create_repository', 'clone_repository', 'pull', 'test', 'install', 'commit', 'push') and (self.state / 'worker-update.pending').exists():
            pending_id = (self.state / 'worker-update.pending').read_text()
            if re.fullmatch(r'[0-9a-f]{32}', pending_id):
                self.recover_worker_update(json.loads((self.state / (pending_id + '.json')).read_text()))
            if (self.state / 'worker-update.pending').exists():
                raise ValueError('Worker update is in progress; poll its existing job status')
        if op == 'test' and data.get('suite') == 'acceptance':
            return self.acceptance_request(data)
        if op == 'test' and data.get('suite', 'internal') not in ('internal', 'worktree_syntax', 'dev_worktree', 'playbook'):
            raise ValueError('suite must be internal, acceptance, dev_worktree, worktree_syntax, or playbook')
        if op == 'test' and data.get('suite') == 'playbook' and self.environment != 'dev':
            raise ValueError('Playbook execution is DEV only')
        if op == 'test' and data.get('suite') == 'dev_worktree' and self.environment != 'dev':
            raise ValueError('Uncommitted worktree tests are DEV only')
        if op == 'test' and data.get('suite') == 'worktree_syntax' and (self.environment != 'dev' or self.config.get('project') != 'blacksheep-storm'):
            raise ValueError('Worktree syntax preflight is Storm DEV only')
        if op in ('git_status','git_history','diff'):
            with self.guard:
                if self.active: raise ValueError('Another job is running')
                with (self.state/'deploy.lock').open('a') as lock:
                    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
                    if op=='git_status':
                        self.validate_at(self.repo,clean=False)
                        status=self.git('status','--porcelain=v1','--untracked-files=normal')
                        return {'ok':True,'head':self.git('rev-parse','HEAD'),'status':status[:100000],'truncated':len(status)>100000}
                    if op=='git_history':
                        if self.environment != 'dev':
                            raise ValueError('git_history is DEV only')
                        self.validate_at(self.repo,clean=False)
                        if set(data) - {'action','environment','project','path','limit'}:
                            raise ValueError('Unsupported git_history argument')
                        limit=data.get('limit', 20)
                        if type(limit) is not int or not 1 <= limit <= 100:
                            raise ValueError('limit must be 1..100')
                        path=data.get('path')
                        if path is not None:
                            if not isinstance(path, str):
                                raise ValueError('path must be a repository-relative file')
                            parts(path)
                            if path.startswith('-'):
                                raise ValueError('Invalid path')
                        args=['log','--no-ext-diff','--format=%H%x09%ct%x09%s','--max-count='+str(limit)]
                        if path is not None:
                            args.extend(['--',path])
                        history=[]
                        for line in self.git(*args).splitlines():
                            fields=line.split(chr(9),2)
                            if len(fields)==3 and re.fullmatch(r'[0-9a-f]{40}',fields[0]):
                                history.append({'commit':fields[0], 'timestamp':int(fields[1]), 'subject':fields[2][:500]})
                        return {'ok':True,'history':history,'path':path,'limit':limit}
                    return dict(ok=True, **self.snapshot(data.get('paths')))
        if op == 'status':
            job = data.get('job_id')
            if job is None:
                # The server's job manager owns lookup semantics; callers need not know an ID.
                jobs = []
                for path in self.state.glob('*.json'):
                    try:
                        item = json.loads(path.read_text())
                        if isinstance(item, dict) and item.get('job_id') == path.stem:
                            jobs.append(item)
                    except (OSError, ValueError):
                        continue
                jobs.sort(key=lambda item: item.get('created_at', 0), reverse=True)
                if data.get('latest') is True:
                    return {'ok': True, 'job': jobs[0] if jobs else None}
                return {'ok': True, 'jobs': jobs[:50]}
            if not isinstance(job, str) or not re.fullmatch(r'[0-9a-f]{32}', job):
                raise ValueError('A valid job_id is required')
            p = self.state / (job + '.json')
            if not p.exists():
                raise ValueError('Job not found')
            result = json.loads(p.read_text())
            if result.get('external_worker_update') and result.get('state') in ('queued', 'running'):
                self.recover_worker_update(result)
                result = json.loads(p.read_text())
            log = self.state / (job + '.log')
            if log.exists():
                with log.open('rb') as f:
                    f.seek(max(0, log.stat().st_size - 4000))
                    result['log_tail'] = f.read().decode('utf-8', errors='replace')
            return {'ok': True, 'job': result}
        if op in ('create_repository', 'clone_repository'):
            if self.config.get('project', 'blacksheep-bridge') != 'blacksheep-bridge':
                raise ValueError('Repository provisioning belongs to the Bridge project')
            from repository_provision import validate
            validate(data)
        if op not in ('https_activate', 'create_repository', 'clone_repository', 'pull', 'test', 'install', 'commit', 'push'):
            raise ValueError('Unsupported action')
        if op == 'install': self.discover_installer()
        if op == 'install' and not self.config.get('installer'): raise ValueError('No installer configured for this project')
        if op == 'https_activate':
            if 'https_activate' not in self.permissions: raise ValueError('HTTPS activation permission required')
            if self.environment != 'dev': raise ValueError('DEV only')
            if not isinstance(data.get('hostname'), str) or not isinstance(data.get('certificate_directory'), str):
                raise ValueError('hostname and certificate_directory required')
            from https_manager import validate_https_plan
            validate_https_plan(self.registry_config, self.config['project'], data['hostname'])
        if op == 'test' and data.get('suite') != 'playbook' and self.config.get('test_commands') == [] and not (self.repo / 'bridge-tests.json').is_file(): raise ValueError('No tests configured for this project')
        if op in ('commit','push'):
            if not isinstance(data.get('expected_head'),str) or not re.fullmatch(r'[0-9a-f]{40}',data['expected_head']):
                raise ValueError('expected_head must be the full reviewed commit hash')
        if op == 'commit':
            if not isinstance(data.get('message'),str) or not data['message'].strip() or len(data['message'])>2000: raise ValueError('Provide a commit message of 1..2000 characters')
            if not isinstance(data.get('expected_snapshot'),str) or not re.fullmatch(r'[0-9a-f]{64}',data['expected_snapshot']): raise ValueError('Provide expected_snapshot from diff')
            if not isinstance(data.get('paths'),list) or not data['paths'] or len(data['paths'])>100: raise ValueError('Select 1..100 files')
            for path in data['paths']: parts(path)
        environment = data.get('environment')
        if environment is not None and environment != self.environment:
            raise ValueError('This instance serves only environment=' + self.environment)
        environment = self.environment
        commit = data.get('commit')
        if op in ('test', 'install', 'https_activate') and (not isinstance(commit, str) or not re.fullmatch(r'[0-9a-f]{40}', commit)):
            raise ValueError('Test/install requires the full commit hash returned by this instance pull')
        with self.guard:
            if self.active:
                raise ValueError('Another deployment job is running')
            job = {'trace': [trace_event('job_queued')], 'job_id': uuid.uuid4().hex, 'project': self.config.get('project', 'blacksheep-bridge'), 'action': op, 'environment': environment, 'state': 'queued', 'created_at': time.time()}
            if op in ('test', 'install', 'https_activate'):
                job['requested_commit'] = commit
                if op == 'test': job['suite'] = data.get('suite', 'internal')
            if op in ('create_repository', 'clone_repository'):
                job['parameters'] = {k: data[k] for k in ('action', 'owner', 'name', 'private', 'description') if k in data}
            if op == 'https_activate':
                job['parameters'] = {k:data[k] for k in ('hostname','certificate_directory') if k in data}
            if op in ('commit','push'):
                job['parameters']={k:data[k] for k in ('expected_head','expected_snapshot','paths','message','author') if k in data}
            self.save(job)
            self.active = job['job_id']
            threading.Thread(target=self.run, args=(job,), daemon=True).start()
            return {'ok': True, 'job_id': job['job_id'], 'state': 'queued'}

    def health(self):
        # Request the public PHP route locally; token stays in a root-readable file.
        import urllib.request
        token = (Path(self.config.get('secrets_root', '/srv/secrets')) / 'blacksheep-bridge' / 'token').read_text().strip()
        from urllib.parse import urlsplit
        url = urlsplit(self.config['api_url'])
        local_url = 'http://127.0.0.1' + (url.path or '/')
        req = urllib.request.Request(local_url,
            data=b'{"operation":"echo","message":"Deployment health check"}',
            headers={'Host': url.netloc, 'Content-Type': 'application/json', 'X-Bridge-Token': token})
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(req, timeout=10) as response:
            reply = json.load(response)
        if reply.get('ok') is not True or reply.get('message') != 'Deployment health check':
            raise RuntimeError('Post-install bridge health check failed')
        return reply.get('trace', [])

    def run(self, job):
        try:
            with (self.state / 'deploy.lock').open('w') as lock:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                job.update(state='running', started_at=time.time())
                self.save(job)
                job.setdefault('trace', []).append(trace_event('job_started'))
                self.validate_at(self.repo, clean=job['action'] not in ('commit','push') and not (job['action'] == 'test' and (job.get('suite') in ('worktree_syntax', 'dev_worktree') or self.dev_test_worktree_allowed())))
                job['trace'].append(trace_event('repository_validated'))
                before = self.git('rev-parse', 'HEAD')
                job['previous_commit'] = before
                if job['action'] in ('create_repository', 'clone_repository'):
                    from repository_provision import provision
                    def checkpoint(**fields):
                        job.update(fields)
                        self.save(job)
                    updated = provision(self.repo / 'var/config/instance.json', job['parameters'], checkpoint)
                    self.registry_refresh(updated)
                elif job['action'] == 'pull':
                    job['trace'].append(trace_event('git_fetch_started'))
                    self.git('fetch', '--no-tags', 'origin', self.config['branch'])
                    target = self.git('rev-parse', 'FETCH_HEAD')
                    self.git('merge', '--ff-only', target)
                    job['commit'] = self.git('rev-parse', 'HEAD')
                    job['trace'].append(trace_event('git_fast_forward_completed'))
                elif job['action'] in ('commit','push'):
                    if before != job['parameters']['expected_head']: raise ValueError('HEAD changed; review again')
                    if job['action']=='commit': self.commit_files(job)
                    else:
                        self.git('push','origin','HEAD:refs/heads/'+self.config['branch'])
                        job['commit']=before
                else:
                    if before != job['requested_commit']:
                        raise ValueError('Repository commit changed; run pull and review again')
                    if job['action'] == 'test' and job.get('suite') == 'playbook':
                        self.run_repository_playbook(job, before)
                    elif job['action'] == 'test' and job.get('suite') == 'worktree_syntax':
                        self.validate_worktree_sources(job, before)
                    elif job['action'] == 'test':
                        self.test_commit(job, before, worktree=job.get('suite') == 'dev_worktree' or self.dev_test_worktree_allowed())
                        job.update(commit=before, tests='passed')
                        job['trace'].append(trace_event('instance_tests_passed'))
                    elif job['action'] == 'https_activate':
                        from https_activation import activate_dev_https
                        if self.environment != 'dev': raise ValueError('DEV only')
                        from https_manager import validate_https_plan
                        config = self.registry_config
                        args = job['parameters']
                        validate_https_plan(config, self.config['project'], args['hostname'])
                        job['https'] = activate_dev_https(config, self.config['project'], args['hostname'], args['certificate_directory'])
                    else:
                        self.install(job, before)
                        if job.get('external_worker_update'):
                            return
                        job['trace'].append(trace_event('post_install_health_passed'))
                job['state'] = 'succeeded'
        except Exception as e:
            job.update(state='failed', error=str(e)[:2000])
        finally:
            if job.get('external_worker_update'):
                # Independent updater owns completion across the worker restart.
                return
            # The installer emits its own event only when its script actually starts.
            log_path = self.state / (job['job_id'] + '.log')
            if log_path.exists():
                with log_path.open(errors='replace') as log:
                    for line in log:
                        if line.startswith('BRIDGE_TRACE '):
                            try:
                                event = json.loads(line[len('BRIDGE_TRACE '):])
                                if event.get('file') == 'install-bridge.sh' and event.get('step') == 'installer_started':
                                    events = job.setdefault('trace', [])
                                    index = next((i + 1 for i, e in enumerate(events) if e['step'] == 'installer_process_started'), len(events))
                                    events.insert(index, event)
                                    break
                            except (ValueError, AttributeError):
                                pass
            job.setdefault('trace', []).append(trace_event('job_finished', job.get('state') == 'succeeded'))
            job['finished_at'] = time.time()
            # Publish completion while holding the same guard used to accept the next job.
            # A caller that sees terminal status can then submit without a stale busy flag.
            with self.guard:
                try:
                    self.save(job)
                finally:
                    self.active = None

class Registry:
    """One instance, one repository root; no peer-instance paths or promotion."""
    def __init__(self, config, state):
        self.managers = {}
        self.environment = config['environment']
        self.permissions=frozenset(config['permissions'])
        if not self.permissions <= set(AUTHORING_ACTIONS): raise ValueError('Unknown instance permissions')
        root = Path(config['project_root']).resolve()
        self.files=Files(root)
        self.state=Path(state);self.state.mkdir(parents=True,exist_ok=True)
        self.file_guard=threading.Lock()
        for name, entry in config['projects'].items():
            if not isinstance(name, str) or not re.fullmatch(r'[a-z0-9][a-z0-9_-]*', name):
                raise ValueError('Invalid registered project name')
            raw = Path(entry['repository'])
            if raw.is_symlink() or raw.resolve() != root / name:
                raise ValueError('Repository must be a direct non-symlink checkout under this instance root')
            entry = dict(entry, project=name, environment=self.environment, api_url=config['api_url'], secrets_root=config.get('secrets_root', '/srv/secrets'), permissions=list(self.permissions), auto_test_install=config.get('auto_test_install',False))
            self.managers[name] = Manager(entry, state)
            self.managers[name].registry_config = config
        for manager in self.managers.values():
            manager.registry_refresh = self.refresh_projects
        if 'blacksheep-bridge' not in self.managers:
            raise ValueError('Bridge must be registered')

    def refresh_projects(self, config):
        root = Path(config['project_root']).resolve()
        with self.file_guard:
            for name, entry in config['projects'].items():
                if name in self.managers:
                    continue
                if not re.fullmatch(r'[a-z0-9][a-z0-9_-]*', name):
                    raise ValueError('Invalid registered project name')
                repo = Path(entry['repository'])
                if repo.is_symlink() or repo.resolve() != root / name:
                    raise ValueError('Invalid new project checkout')
                entry = dict(entry, project=name, environment=self.environment, api_url=config['api_url'],
                             secrets_root=config.get('secrets_root', '/srv/secrets'), permissions=list(self.permissions),
                             auto_test_install=config.get('auto_test_install', False))
                self.managers[name] = Manager(entry, self.state, recover=False)
                self.managers[name].registry_config = config
                self.managers[name].registry_refresh = self.refresh_projects

    def request(self, data):
        if data.get('environment') is not None and data['environment'] != self.environment:
            raise ValueError('This instance serves only environment=' + self.environment)
        action=data.get('action')
        if action not in self.permissions: raise ValueError('Action is not permitted by this instance configuration')
        if action in FILE_ACTIONS:
            project=data.get('project')
            if project is not None and project not in self.managers: raise ValueError('Unknown project')
            files=Files(self.managers[project].repo) if project else self.files
            with self.file_guard:
                with (self.state/'deploy.lock').open('a') as lock:
                    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
                    path=data.get('path','')
                    if action in ('list','scan'): result=files.list(path,action=='scan',data.get('offset',0),data.get('limit',200))
                    elif action=='read': result=files.read(path)
                    elif action=='write': result=files.write(data)
                    elif action=='mkdir': result=files.mkdir(path)
                    elif action=='rename': result=files.rename(data)
                    elif action=='delete': result=files.delete(data)
                    else: result=files.search(path,data.get('query'),data.get('offset',0))
                    return dict(ok=True,environment=self.environment,**result)
        if action == 'service_control':
            from service_control_handler import handle as service_handle
            return dict(ok=True, environment=self.environment,
                        **service_handle({'environment': self.environment,
                                          'action': data.get('service_action'),
                                          'unit': data.get('unit')}, authorized=True))
        if action == 'projects':
            return {'ok': True, 'environment': self.environment, 'default_project': 'blacksheep-bridge', 'worker_commit': self.managers['blacksheep-bridge'].worker_revision, 'projects': [
                {'project': name, 'branch': manager.config['branch'],
                 'environments': [self.environment], 'actions': manager.actions()}
                for name, manager in sorted(self.managers.items())]}
        project = data.get('project', 'blacksheep-bridge')
        if not isinstance(project, str) or project not in self.managers:
            raise ValueError('Unknown project; request action=projects for registered names')
        reply = self.managers[project].request(data)
        if data.get('action') == 'status' and reply.get('job', {}).get('project', 'blacksheep-bridge') != project:
            raise ValueError('Job belongs to a different project')
        return dict(reply, project=project, environment=self.environment)

class Handler(socketserver.StreamRequestHandler):
    def handle(self):
        self.request.settimeout(5)
        trace = [trace_event('request_received')]
        try:
            raw = self.rfile.readline(MAX_REQUEST_BYTES+1)
            if len(raw) > MAX_REQUEST_BYTES or not raw.endswith(b'\n'):
                raise ValueError('Invalid request size')
            data = json.loads(raw)
            if not isinstance(data, dict):
                raise ValueError('Expected object')
            reply = self.server.manager.request(data)
        except Exception as e:
            reply = {'ok': False, 'error': str(e)[:2000]}
        trace.append(trace_event('response_ready', reply.get('ok') is True))
        reply['trace'] = trace
        self.wfile.write(json.dumps(reply,ensure_ascii=False).encode() + b'\n')

if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument('--config', required=True)
    args = parser.parse_args()
    config_path = Path(args.config).resolve()
    config = json.loads(config_path.read_text())
    application = Path(__file__).resolve().parents[1]
    if config.get('schema_version') != 4 or Path(config['application_root']).resolve() != application:
        raise RuntimeError('Bootstrap this instance before starting its worker')
    if Path(config['project_root']).resolve() != application.parent:
        raise RuntimeError('Project root must belong to this installation')
    if config_path != application / 'var/config/instance.json':
        raise RuntimeError('Configuration must belong to this installation')
    os.umask(0o007)
    sock = application / 'var/run/deploy/deploy.sock'
    if sock.exists() or sock.is_symlink():
        import stat
        if sock.is_symlink() or not stat.S_ISSOCK(sock.lstat().st_mode):
            raise RuntimeError('Unexpected socket path')
        sock.unlink()
    manager = Registry(config, application / 'var/jobs')
    with socketserver.ThreadingUnixStreamServer(str(sock), Handler) as server:
        os.chmod(sock, 0o660)
        server.manager = manager
        server.serve_forever()
