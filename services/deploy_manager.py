#!/usr/bin/env python3
"""Fixed-repository asynchronous deployment service. Root-owned configuration only."""
import fcntl
import json
import os
import re
import signal
import socketserver
import subprocess
import threading
import time
import uuid
from pathlib import Path

def trace_event(step, ok=True, file='services/deploy_manager.py'):
    return {'file': file, 'step': step, 'ok': ok}

class Manager:
    def __init__(self, config, state):
        self.config = config
        self.repo = Path(config['repository']).resolve()
        self.live = Path(config['live_repository']).resolve()
        if self.repo == self.live:
            raise ValueError('Development and live checkouts must differ')
        self.state = Path(state)
        self.state.mkdir(parents=True, exist_ok=True)
        self.guard = threading.Lock()
        self.active = None
        self.recover()

    def recover(self):
        for p in self.state.glob('*.json'):
            data = json.loads(p.read_text())
            if data.get('state') in ('queued', 'running'):
                data.update(state='interrupted', error='Deployment manager restarted; inspect before retrying')
                self.save(data)

    def save(self, data):
        target = self.state / (data['job_id'] + '.json')
        temp = target.with_suffix('.tmp')
        temp.write_text(json.dumps(data))
        temp.replace(target)

    def git_at(self, repo, *args):
        env = dict(os.environ, GIT_TERMINAL_PROMPT='0', GIT_CONFIG_NOSYSTEM='1')
        p = subprocess.run(['/usr/bin/git', '-c', 'core.hooksPath=/dev/null', '-C', str(repo), *args],
                           stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=90, env=env)
        if p.returncode:
            raise RuntimeError(p.stderr[-2000:] or 'Git command failed')
        return p.stdout.strip()

    def git(self, *args):
        return self.git_at(self.repo, *args)

    def validate_at(self, repo):
        if repo.is_symlink() or self.git_at(repo, 'rev-parse', '--show-toplevel') != str(repo):
            raise ValueError('Configured directory is not an independent repository root')
        if self.git_at(repo, 'remote', 'get-url', 'origin') != self.config['origin']:
            raise ValueError('Repository origin does not match configured origin')
        if self.git_at(repo, 'symbolic-ref', '--short', 'HEAD') != self.config['branch']:
            raise ValueError('Repository is on a different branch')
        if self.git_at(repo, 'status', '--porcelain'):
            raise ValueError('Repository has local changes; update refused')

    def validate(self):
        self.validate_at(self.repo)

    def execute_installer(self, job, repo):
        installer = repo / 'install-bridge.sh'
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

    def test_commit(self, job, commit):
        # Tests execute from dev; no live service or Apache changes are made here.
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE='1')
        commands = [
            ['/usr/bin/python3', '-m', 'unittest', '-q', 'test_deploy.py'],
            ['/usr/bin/php', '-l', 'public/bridge.php'],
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
                    raise RuntimeError('Development tests failed; inspect log_tail')
        self.validate()
        if self.git('rev-parse', 'HEAD') != commit:
            raise ValueError('Development commit changed during tests')
        receipt = self.state / ('tested-' + self.config.get('project', 'blacksheep-bridge') + '-' + commit + '.json')
        temp = receipt.with_suffix('.tmp')
        temp.write_text(json.dumps({'commit': commit, 'passed': True, 'job_id': job['job_id']}))
        temp.replace(receipt)

    def promote(self, job, commit):
        receipt = self.state / ('tested-' + self.config.get('project', 'blacksheep-bridge') + '-' + commit + '.json')
        if not receipt.is_file() or json.loads(receipt.read_text()).get('passed') is not True:
            raise ValueError('Run a successful dev test job for this exact commit before installation')
        self.validate_at(self.live)
        previous = self.git_at(self.live, 'rev-parse', 'HEAD')
        job['previous_live_commit'] = previous
        self.save(job)
        self.git_at(self.live, 'fetch', '--no-tags', str(self.repo), commit)
        self.git_at(self.live, 'merge-base', '--is-ancestor', previous, commit)
        worker_files = ('services/deploy_manager.py', 'install-deploy.sh', 'deploy/blacksheep-deploy.service')
        if self.git_at(self.live, 'diff', '--name-only', previous, commit, '--', *worker_files):
            raise ValueError('Worker update requires manual SSH promotion and bootstrap')
        self.git_at(self.live, 'merge', '--ff-only', commit)
        job['trace'].append(trace_event('tested_commit_promoted_to_live'))
        try:
            self.execute_installer(job, self.live)
            health_trace = self.health()
            if isinstance(health_trace, list): job['trace'].extend(health_trace)
            job.update(health_check='passed', commit=commit)
        except Exception:
            # Restore only this known promotion, and only while live remains clean.
            self.validate_at(self.live)
            if self.git_at(self.live, 'rev-parse', 'HEAD') != commit:
                raise RuntimeError('Live HEAD changed; automatic rollback refused')
            self.git_at(self.live, 'reset', '--hard', previous)
            try:
                self.execute_installer(job, self.live)
                self.health()
                job['rollback'] = 'succeeded'
            except Exception as error:
                job['rollback'] = 'failed'
                job['rollback_error'] = str(error)[:2000]
            self.save(job)
            raise

    def request(self, data):
        op = data.get('action')
        if op == 'status':
            job = data.get('job_id')
            if not isinstance(job, str) or not re.fullmatch(r'[0-9a-f]{32}', job):
                raise ValueError('A valid job_id is required')
            p = self.state / (job + '.json')
            if not p.exists():
                raise ValueError('Job not found')
            result = json.loads(p.read_text())
            log = self.state / (job + '.log')
            if log.exists():
                with log.open('rb') as f:
                    f.seek(max(0, log.stat().st_size - 4000))
                    result['log_tail'] = f.read().decode('utf-8', errors='replace')
            return {'ok': True, 'job': result}
        if op not in ('pull', 'test', 'install'):
            raise ValueError('Use pull, test, install or status')
        environment = data.get('environment')
        expected = 'live' if op == 'install' else 'dev'
        if environment != expected:
            raise ValueError('Explicit environment=' + expected + ' required for ' + op)
        commit = data.get('commit')
        if op in ('test', 'install') and (not isinstance(commit, str) or not re.fullmatch(r'[0-9a-f]{40}', commit)):
            raise ValueError('Test/install requires the full commit hash returned by dev pull')
        with self.guard:
            if self.active:
                raise ValueError('Another deployment job is running')
            job = {'trace': [trace_event('job_queued')], 'job_id': uuid.uuid4().hex, 'project': self.config.get('project', 'blacksheep-bridge'), 'action': op, 'environment': environment, 'state': 'queued', 'created_at': time.time()}
            if op in ('test', 'install'):
                job['requested_commit'] = commit
            self.save(job)
            self.active = job['job_id']
            threading.Thread(target=self.run, args=(job,), daemon=True).start()
            return {'ok': True, 'job_id': job['job_id'], 'state': 'queued'}

    def health(self):
        # Request the public PHP route locally; token stays in a root-readable file.
        import urllib.request
        token = (Path(os.environ.get('BLACKSHEEP_SECRETS_ROOT', '/srv/secrets')) / 'blacksheep-bridge' / 'token').read_text().strip()
        req = urllib.request.Request('http://127.0.0.1/openai/bridge',
            data=b'{"operation":"echo","message":"Deployment health check"}',
            headers={'Host': 'blacksheep-node-c04fe.com', 'Content-Type': 'application/json', 'X-Bridge-Token': token})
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
                self.validate()
                job['trace'].append(trace_event('repository_validated'))
                before = self.git('rev-parse', 'HEAD')
                job['previous_commit'] = before
                if job['action'] == 'pull':
                    job['trace'].append(trace_event('git_fetch_started'))
                    self.git('fetch', '--no-tags', 'origin', self.config['branch'])
                    target = self.git('rev-parse', 'FETCH_HEAD')
                    self.git('merge', '--ff-only', target)
                    job['commit'] = self.git('rev-parse', 'HEAD')
                    job['trace'].append(trace_event('git_fast_forward_completed'))
                else:
                    if before != job['requested_commit']:
                        raise ValueError('Repository commit changed; run pull and review again')
                    if job['action'] == 'test':
                        self.test_commit(job, before)
                        job.update(commit=before, tests='passed')
                        job['trace'].append(trace_event('dev_tests_passed'))
                    else:
                        self.promote(job, before)
                        job['trace'].append(trace_event('post_install_health_passed'))
                job['state'] = 'succeeded'
        except Exception as e:
            job.update(state='failed', error=str(e)[:2000])
        finally:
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
    """Explicit project registry generated locally by bootstrap, not client-supplied paths."""
    def __init__(self, config, state, root='/srv/dev', live_root='/srv/apps'):
        self.managers = {}
        root = Path(root).resolve()
        live_root = Path(live_root).resolve()
        if root == live_root: raise ValueError('Environment roots must differ')
        entries = config.get('projects') or {'blacksheep-bridge': config}
        for name, entry in entries.items():
            if not isinstance(name, str) or not re.fullmatch(r'[a-z0-9][a-z0-9_-]*', name):
                raise ValueError('Invalid registered project name')
            raw = Path(entry['repository'])
            if raw.is_symlink() or raw.resolve() != root / name:
                raise ValueError('Development repository must be a direct non-symlink checkout under dev')
            live = Path(entry['live_repository'])
            if live.is_symlink() or live.resolve() != live_root / name:
                raise ValueError('Live repository must be directly under apps')
            entry = dict(entry, project=name)
            self.managers[name] = Manager(entry, state)
        if 'blacksheep-bridge' not in self.managers:
            raise ValueError('Bridge must be registered')

    def request(self, data):
        if data.get('action') == 'projects':
            return {'ok': True, 'default_project': 'blacksheep-bridge', 'projects': [
                {'project': name, 'branch': manager.config['branch'],
                 'environments': ['dev', 'live'],
                 'actions': ['pull', 'test', 'install', 'status'] if name == 'blacksheep-bridge' else ['pull', 'status']}
                for name, manager in sorted(self.managers.items())]}
        project = data.get('project', 'blacksheep-bridge')
        if not isinstance(project, str) or project not in self.managers:
            raise ValueError('Unknown project; request action=projects for registered names')
        if data.get('action') in ('test', 'install') and project != 'blacksheep-bridge':
            raise ValueError('Install is configured only for blacksheep-bridge; other projects support pull/status')
        reply = self.managers[project].request(data)
        if data.get('action') == 'status' and reply.get('job', {}).get('project', 'blacksheep-bridge') != project:
            raise ValueError('Job belongs to a different project')
        return dict(reply, project=project)

class Handler(socketserver.StreamRequestHandler):
    def handle(self):
        self.request.settimeout(5)
        trace = [trace_event('request_received')]
        try:
            raw = self.rfile.readline(4097)
            if len(raw) > 4096 or not raw.endswith(b'\n'):
                raise ValueError('Invalid request size')
            data = json.loads(raw)
            if not isinstance(data, dict):
                raise ValueError('Expected object')
            reply = self.server.manager.request(data)
        except Exception as e:
            reply = {'ok': False, 'error': str(e)[:2000]}
        trace.append(trace_event('response_ready', reply.get('ok') is True))
        reply['trace'] = trace
        self.wfile.write(json.dumps(reply).encode() + b'\n')

if __name__ == '__main__':
    os.umask(0o007)
    config = json.loads(Path('/srv/apps/blacksheep-bridge/var/config/deploy.json').read_text())
    sock = Path('/srv/apps/blacksheep-bridge/var/run/deploy/deploy.sock')
    if sock.exists():
        import stat
        if not stat.S_ISSOCK(sock.lstat().st_mode):
            raise RuntimeError('Unexpected socket path')
        sock.unlink()
    if config.get('schema_version') != 2:
        raise RuntimeError('Environment migration and bootstrap are required before starting this worker')
    manager = Registry(config, '/srv/apps/blacksheep-bridge/var/jobs')
    with socketserver.ThreadingUnixStreamServer(str(sock), Handler) as server:
        os.chmod(sock, 0o660)
        server.manager = manager
        server.serve_forever()
