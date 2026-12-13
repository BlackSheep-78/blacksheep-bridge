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

    def git(self, *args):
        env = dict(os.environ, GIT_TERMINAL_PROMPT='0', GIT_CONFIG_NOSYSTEM='1')
        p = subprocess.run(['/usr/bin/git', '-c', 'core.hooksPath=/dev/null', '-C', str(self.repo), *args],
                           stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=90, env=env)
        if p.returncode:
            raise RuntimeError(p.stderr[-2000:] or 'Git command failed')
        return p.stdout.strip()

    def validate(self):
        if self.git('rev-parse', '--show-toplevel') != str(self.repo):
            raise ValueError('Configured directory is not the repository root')
        if self.git('remote', 'get-url', 'origin') != self.config['origin']:
            raise ValueError('Repository origin does not match configured origin')
        if self.git('symbolic-ref', '--short', 'HEAD') != self.config['branch']:
            raise ValueError('Repository is on a different branch')
        if self.git('status', '--porcelain'):
            raise ValueError('Repository has local changes; update refused')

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
        if op not in ('pull', 'install'):
            raise ValueError('Use pull, install or status')
        commit = data.get('commit')
        if op == 'install' and (not isinstance(commit, str) or not re.fullmatch(r'[0-9a-f]{40}', commit)):
            raise ValueError('Install requires the full commit hash returned by pull')
        with self.guard:
            if self.active:
                raise ValueError('Another deployment job is running')
            job = {'trace': [trace_event('job_queued')], 'job_id': uuid.uuid4().hex, 'project': self.config.get('project', 'blacksheep-bridge'), 'action': op, 'state': 'queued', 'created_at': time.time()}
            if op == 'install':
                job['requested_commit'] = commit
            self.save(job)
            self.active = job['job_id']
            threading.Thread(target=self.run, args=(job,), daemon=True).start()
            return {'ok': True, 'job_id': job['job_id'], 'state': 'queued'}

    def health(self):
        # Request the public PHP route locally; token stays in a root-readable file.
        import urllib.request
        token = Path('/srv/apps/secrets/blacksheep-bridge/token').read_text().strip()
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
                    installer = self.repo / 'install-bridge.sh'
                    if installer.is_symlink() or not installer.is_file():
                        raise ValueError('Expected install-bridge.sh is missing or is a symlink')
                    with (self.state / (job['job_id'] + '.log')).open('wb') as log:
                        p = subprocess.Popen(['/bin/bash', str(installer)], cwd=str(self.repo),
                            stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
                        job['trace'].append(trace_event('installer_process_started'))
                        self.save(job)
                        try:
                            p.wait(timeout=600)
                        except subprocess.TimeoutExpired:
                            os.killpg(p.pid, signal.SIGTERM)
                            try:
                                p.wait(timeout=10)
                            except subprocess.TimeoutExpired:
                                os.killpg(p.pid, signal.SIGKILL)
                                p.wait()
                            raise RuntimeError('Installer timed out; inspect logs and service state before retrying')
                    job['installer_exit_code'] = p.returncode
                    if p.returncode:
                        raise RuntimeError('Installer failed; inspect log_tail. Existing installer rollback applies.')
                    health_trace = self.health()
                    if isinstance(health_trace, list):
                        job['trace'].extend(health_trace)
                    job['trace'].append(trace_event('post_install_health_passed'))
                    job.update(commit=before, health_check='passed')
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
            self.save(job)
            with self.guard:
                self.active = None

class Registry:
    """Explicit project registry generated locally by bootstrap, not client-supplied paths."""
    def __init__(self, config, state, root='/srv/apps'):
        self.managers = {}
        root = Path(root).resolve()
        entries = config.get('projects') or {'blacksheep-bridge': config}
        for name, entry in entries.items():
            if not isinstance(name, str) or not re.fullmatch(r'[a-z0-9][a-z0-9_-]*', name):
                raise ValueError('Invalid registered project name')
            raw = Path(entry['repository'])
            if raw.is_symlink() or raw.resolve() != root / name:
                raise ValueError('Project must be a direct non-symlink checkout under apps')
            entry = dict(entry, project=name)
            self.managers[name] = Manager(entry, state)
        if 'blacksheep-bridge' not in self.managers:
            raise ValueError('Bridge must be registered')

    def request(self, data):
        if data.get('action') == 'projects':
            return {'ok': True, 'default_project': 'blacksheep-bridge', 'projects': [
                {'project': name, 'branch': manager.config['branch'],
                 'actions': ['pull', 'install', 'status'] if name == 'blacksheep-bridge' else ['pull', 'status']}
                for name, manager in sorted(self.managers.items())]}
        project = data.get('project', 'blacksheep-bridge')
        if not isinstance(project, str) or project not in self.managers:
            raise ValueError('Unknown project; request action=projects for registered names')
        if data.get('action') == 'install' and project != 'blacksheep-bridge':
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
    manager = Registry(config, '/srv/apps/blacksheep-bridge/var/jobs')
    with socketserver.ThreadingUnixStreamServer(str(sock), Handler) as server:
        os.chmod(sock, 0o660)
        server.manager = manager
        server.serve_forever()
