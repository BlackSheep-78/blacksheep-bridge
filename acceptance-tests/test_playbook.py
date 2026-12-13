"""Local execution-layer checks; never contacts configured public hosts."""
import contextlib
import base64
import hashlib
import http.server
import html
import io
import os
import subprocess
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest import mock
import urllib.parse
import uuid
from play import execute, plan, expand
import run
import history

def remove_prefix(value, prefix):
    return value[len(prefix):] if value.startswith(prefix) else value

def case_count():
    return len(unittest.defaultTestLoader.getTestCaseNames(run.Acceptance))

class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args): pass
    def reply(self, status, value):
        self.send_response(status)
        query = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
        render_html = query.get('view') == ['html']
        self.send_header('Content-Type', 'text/html' if render_html else 'application/json')
        if status == 405:
            self.send_header('Allow', 'GET, POST')
        self.end_headers()
        if self.command == 'HEAD':
            return
        content = json.dumps(value)
        if render_html:
            content = '<h1>Bridge diagnostics</h1><pre id="details">' + html.escape(content) + '</pre>'
        self.wfile.write(content.encode())
    def failure_fixture(self):
        scenario = remove_prefix(urllib.parse.urlsplit(self.path).path, '/failure/')
        if scenario not in self.server.failure_codes: return False
        self.reply(self.server.failure_codes[scenario], {'ok': False, 'error': 'Isolated fixture failure: ' + scenario})
        return True
    def do_GET(self):
        if self.failure_fixture(): return
        query = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query, keep_blank_values=True)
        if any('[' in key for key in query):
            self.reply(400, {'ok': False, 'error': 'Invalid parameter type'})
            return
        view = query.pop('view', ['json'])
        if view not in (['json'], ['html']):
            self.reply(400, {'ok': False, 'error': 'Invalid view'})
            return
        if not query:
            environment = 'dev' if self.server.authoring else 'live'
            actions = ['projects', 'status', 'pull', 'install']
            if self.server.authoring: actions += ['test', 'mkdir', 'write', 'list', 'scan', 'search', 'read', 'git_status', 'diff', 'commit', 'push']
            self.reply(200, {'ok': True, 'api': 'Blacksheep Bridge', 'version': '1.5', 'environment': environment,
                            'deployment_endpoint': 'http://127.0.0.1:{}/'.format(self.server.server_port),
                            'authentication': {'diagnostic_header': 'X-Bridge-Token', 'deployment_header': 'X-Bridge-Deploy-Token'},
                            'transport': {'https_required_for_deployment': False},
                            'diagnostics': {'method': 'GET'},
                            'requests': [{'header': 'X-Bridge-Deploy-Token', 'environment': environment, 'actions': actions},
                                         {'operation': 'command', 'required': {'command': ['pwd', 'whoami', 'uname -s', 'python3 --version']}}],
                            'trace': [{'step': 'php_reached', 'ok': True}]})
        elif query.get('test') == ['php']: self.reply(200, {'ok': True, 'service': 'blacksheep-bridge-php'})
        elif query.get('test') == ['socket']:
            self.reply(200, {'ok': True, 'scope': 'Socket connectivity only; Python response not tested', 'trace': [{'step': 'python_socket_connected', 'ok': True}]})
        elif query.get('test', [''])[0] in ('chain', 'ping', 'status', 'echo'):
            if len(query.get('message', ['Bridge health check'])[0].encode('utf-8')) > 1000:
                self.reply(400, {'ok': False, 'error': 'Message too long'})
                return
            self.reply(200, {'ok': True, 'service': 'blacksheep-bridge-python',
                            'message': query.get('message', ['Bridge health check'])[0],
                            'trace': [{'step': step, 'ok': True} for step in
                                      ['php_reached', 'request_validated', 'message_validated', 'python_socket_connected',
                                       'request_sent_to_python', 'python_response_received', 'python_echo_verified']]})
        else: self.reply(400, {'ok': False, 'error': 'Invalid request'})
    def do_POST(self):
        if self.failure_fixture(): return
        management = 'X-Bridge-Deploy-Token' in self.headers
        header = 'X-Bridge-Deploy-Token' if management else 'X-Bridge-Token'
        if self.headers.get(header) != 'fixture-token':
            self.reply(401, {'ok': False, 'error': 'Missing token'})
            return
        size = int(self.headers.get('Content-Length', 0))
        raw = self.rfile.read(size)
        if size > (786432 if management else 8192):
            self.reply(413, {'ok': False, 'error': 'Request too large'})
            return
        try:
            data = json.loads(raw)
        except ValueError:
            data = None
        if management:
            if isinstance(data, dict) and data.get('environment') == 'acceptance-wrong-environment':
                self.reply(422, {'ok': False, 'error': 'Wrong environment'})
                return
            if isinstance(data, dict) and data.get('project') == 'acceptance-fixture-workflow' and data.get('action') != 'status':
                self.workflow_request(data)
                return
            if not self.server.authoring and isinstance(data, dict) and data.get('action') in ('diff', 'commit', 'push', 'test'):
                self.reply(400, {'ok': False, 'error': 'Action unavailable'})
                return
            if isinstance(data, dict) and data.get('action') == 'install':
                project = data.get('project', '')
                scenario = remove_prefix(project, 'acceptance-fixture-install-')
                commit = data.get('commit')
                if scenario == 'no_installer' or not isinstance(commit, str) or len(commit) != 40 or any(c not in '0123456789abcdef' for c in commit):
                    self.reply(422, {'ok': False, 'error': 'Invalid install request'})
                    return
                job_id = uuid.uuid4().hex
                job = {'job_id': job_id, 'project': project, 'action': 'install', 'requested_commit': commit}
                if scenario in ('receipt', 'auto_test'):
                    job.update(state='succeeded', commit=commit, installer_exit_code=0, health_check='not_configured')
                    if scenario == 'auto_test':
                        receipt = self.server.receipt_dir / ('tested-' + project + '-' + commit + '.json')
                        receipt.write_text(json.dumps({'commit': commit, 'passed': True, 'job_id': job_id}))
                else:
                    job['state'] = 'failed'
                    if scenario == 'installer_failure': job.update(error='Installer failed; inspect log_tail', installer_exit_code=7)
                    elif scenario == 'test_failure': job['error'] = 'Instance tests failed; inspect log_tail'
                    else: job['error'] = 'Repository commit changed; run pull and review again'
                self.server.fixture_jobs[job_id] = job
                self.reply(200, {'ok': True, 'job_id': job_id, 'state': 'queued'})
            elif isinstance(data, dict) and data.get('action') == 'test':
                project = data.get('project')
                scenario = remove_prefix(project, 'acceptance-fixture-test-') if isinstance(project, str) else ''
                if scenario == 'unsupported':
                    self.reply(422, {'ok': False, 'error': 'No tests configured for this project'})
                    return
                job_id = uuid.uuid4().hex
                commit = data['commit']
                job = {'job_id': job_id, 'project': project, 'action': 'test', 'requested_commit': commit,
                       'state': 'succeeded' if scenario == 'passing' else 'failed'}
                if scenario == 'passing':
                    job.update(commit=commit, tests='passed')
                    receipt = self.server.receipt_dir / ('tested-' + project + '-' + commit + '.json')
                    receipt.write_text(json.dumps({'commit': commit, 'passed': True, 'job_id': job_id}))
                else: job['error'] = 'Instance tests failed; inspect log_tail'
                self.server.fixture_jobs[job_id] = job
                self.reply(200, {'ok': True, 'job_id': job_id, 'state': 'queued'})
            elif isinstance(data, dict) and data.get('action') == 'pull':
                project = data['project']
                scenario = remove_prefix(project, 'acceptance-fixture-pull-')
                job_id = uuid.uuid4().hex
                self.server.pulled.add(scenario)
                if project == 'acceptance-fixture-jobs' or project in ('acceptance-fixture-isolation-a', 'acceptance-fixture-isolation-b'): scenario = 'clean'
                self.server.fixture_jobs[job_id] = {'job_id': job_id, 'project': project,
                    'action': 'pull', 'state': 'succeeded' if scenario == 'clean' else 'failed',
                    'previous_commit': '1' * 40, 'commit': '3' * 40,
                    **({'error': 'Seeded pull failure: ' + scenario} if scenario != 'clean' else {})}
                self.reply(200, {'ok': True, 'job_id': job_id, 'state': 'queued'})
            elif isinstance(data, dict) and data.get('action') == 'push':
                job_id = uuid.uuid4().hex
                rejected = data['expected_head'] != '3' * 40 or data['project'] != 'acceptance-fixture-git'
                error = ('non-fast-forward rejected' if data['project'] == 'acceptance-fixture-nonfast'
                         else 'Permission denied' if data['project'] == 'acceptance-fixture-authfailure' else 'HEAD changed; review again')
                self.server.fixture_jobs[job_id] = {'job_id': job_id, 'project': data['project'], 'state': 'failed' if rejected else 'succeeded',
                    'action': 'push', 'commit': data['expected_head'], **({'error': error} if rejected else {})}
                self.reply(200, {'ok': True, 'job_id': job_id, 'state': 'queued'})
            elif isinstance(data, dict) and data.get('action') == 'commit':
                job_id = uuid.uuid4().hex
                self.server.git_committed = True
                self.server.fixture_jobs[job_id] = {'job_id': job_id, 'project': data['project'], 'state': 'succeeded',
                    'action': 'commit', 'commit': '3' * 40, 'parameters': data}
                self.reply(200, {'ok': True, 'job_id': job_id, 'state': 'queued'})
            elif isinstance(data, dict) and data.get('action') == 'status' and isinstance(data.get('job_id'), str) and data.get('job_id') in self.server.fixture_jobs:
                job = dict(self.server.fixture_jobs[data['job_id']])
                if job['project'] != data.get('project'):
                    self.reply(422, {'ok': False, 'error': 'Job belongs to a different project'})
                    return
                if job['project'] == 'acceptance-fixture-jobs':
                    count = self.server.job_polls.get(job['job_id'], 0)
                    self.server.job_polls[job['job_id']] = count + 1
                    job['state'] = ('queued', 'running', 'succeeded')[min(count, 2)]
                self.reply(200, {'ok': True, 'job': job})
            elif isinstance(data, dict) and data.get('action') == 'diff':
                paths = data.get('paths')
                if paths not in (['unstaged.txt', 'untracked.txt'], ['staged.txt', 'unstaged.txt', 'untracked.txt']):
                    self.reply(422, {'ok': False, 'error': 'Invalid paths'})
                else:
                    contents = {p: self.server.fixture_files[p] for p in paths}
                    committed = self.server.git_committed
                    self.reply(200, {'ok': True, 'head': ('3' if committed else '1') * 40, 'paths': sorted(paths), 'snapshot': '2' * 64,
                        'truncated': False, 'unstaged': '' if committed else 'diff --git a/unstaged.txt b/unstaged.txt\n+acceptance changed',
                        'status': '' if committed else ' M unstaged.txt\x00?? untracked.txt\x00',
                        'staged': '', 'untracked': [] if committed else ['untracked.txt'],
                        'file_versions': {p: hashlib.sha256(c).hexdigest() for p, c in contents.items()},
                        'file_blobs': {p: hashlib.sha1(b'blob ' + str(len(c)).encode() + b'\x00' + c).hexdigest() for p, c in contents.items()}})
            elif isinstance(data, dict) and data.get('action') == 'git_status':
                self.server.git_committed = False
                self.reply(200, {'ok': True, 'project': data.get('project'), 'head': '1' * 40, 'truncated': False,
                                'status': 'M  staged.txt\n M unstaged.txt\n?? untracked.txt\n'})
            elif isinstance(data, dict) and data.get('action') in ('mkdir', 'write', 'list', 'scan', 'search', 'read'):
                if not self.server.authoring:
                    self.reply(400, {'ok': False, 'error': 'Action unavailable'})
                    return
                try:
                    if data.get('action') == 'read' and data.get('path') == 'isolation-marker.txt':
                        prefix = 'dev' if self.server.authoring else 'live'
                        content = (prefix + ':' + data['project']).encode()
                        result = {'content': base64.b64encode(content).decode(), 'encoding': 'base64'}
                    else:
                        result = self.files_request(data)
                    self.reply(200, {'ok': True, 'environment': 'dev', **result})
                except (ValueError, KeyError):
                    self.reply(422, {'ok': False, 'error': 'Invalid file request'})
            elif isinstance(data, dict) and (data.get('environment') == 'acceptance-wrong-environment' or data.get('action') == 'status'):
                self.reply(422, {'ok': False, 'error': 'Invalid management fields'})
            elif isinstance(data, dict) and data.get('action') == 'projects':
                self.server.pulled.discard('clean')
                for receipt in self.server.receipt_dir.glob('tested-*.json'): receipt.unlink()
                seeded = self.server.receipt_dir / ('tested-acceptance-fixture-install-receipt-' + '7' * 40 + '.json')
                seeded.write_text(json.dumps({'commit': '7' * 40, 'passed': True, 'job_id': '8' * 32}))
                self.reply(200, {'ok': True, 'environment': 'dev', 'default_project': 'blacksheep-bridge',
                                'projects': [{'project': 'blacksheep-bridge', 'branch': 'main', 'environments': ['dev'],
                                              'actions': ['status', 'pull', 'install']},
                                             {'project': 'acceptance-fixture-workflow', 'branch': 'main', 'environments': ['dev'],
                                              'actions': ['pull', 'install'] + (['read', 'write', 'diff', 'commit', 'push'] if self.server.authoring else [])},
                                             *[{'project': name, 'branch': 'main', 'environments': ['dev'],
                                                'actions': ['pull'] + (['read'] if self.server.authoring else [])}
                                               for name in ('acceptance-fixture-isolation-a', 'acceptance-fixture-isolation-b')],
                                             {'project': 'acceptance-fixture-jobs', 'branch': 'main',
                                              'environments': ['dev'], 'actions': ['pull']},
                                             *[{'project': 'acceptance-fixture-install-' + scenario, 'branch': 'main',
                                                'environments': ['dev'], 'actions': ['pull'] + ([] if scenario == 'no_installer' else ['install'])}
                                               for scenario in ('receipt', 'auto_test', 'installer_failure', 'stale_commit', 'no_installer', 'test_failure')],
                                             *[{'project': 'acceptance-fixture-test-' + scenario, 'branch': 'main',
                                                'environments': ['dev'], 'actions': ['pull'] + ([] if scenario == 'unsupported' else ['test'])}
                                               for scenario in ('passing', 'failing', 'unsupported')],
                                             *[{'project': 'acceptance-fixture-pull-' + scenario, 'branch': 'main',
                                                'environments': ['dev'], 'actions': ['pull']}
                                               for scenario in ('clean', 'dirty', 'diverged', 'fetch_failure')],
                                             *[{'project': p, 'branch': 'main', 'environments': ['dev'], 'actions': ['git_status', 'diff', 'commit', 'push']}
                                               for p in ('acceptance-fixture-git', 'acceptance-fixture-nonfast', 'acceptance-fixture-authfailure')]]})
            else:
                self.reply(400, {'ok': False, 'error': 'Action unavailable'})
            return
        if isinstance(data, dict) and data.get('operation') == 'command':
            command = data.get('command')
            outputs = {'pwd': '/fixture/services\n', 'whoami': 'fixture\n', 'uname -s': 'Linux\n', 'python3 --version': 'Python 3.12.0\n'}
            if not isinstance(command, str) or command not in outputs:
                self.reply(400, {'ok': False, 'error': 'Invalid command'})
            else:
                self.reply(200, {'ok': True, 'service': 'blacksheep-bridge-python', 'operation': 'command',
                                'command': command, 'exit_code': 0, 'stdout': outputs[command], 'stderr': ''})
            return
        if (not isinstance(data, dict) or data.get('operation', 'echo') != 'echo'
                or not isinstance(data.get('message'), str) or len(data['message'].encode('utf-8')) > 1000):
            self.reply(400, {'ok': False, 'error': 'Invalid request'})
            return
        self.reply(200, {'ok': True, 'service': 'blacksheep-bridge-python', 'message': data['message'],
                        'trace': [{'step': step, 'ok': True} for step in ['token_validated', 'python_response_received']]})
    def do_PUT(self): self.reply(405, {'ok': False, 'error': 'Unsupported method'})
    do_DELETE = do_PATCH = do_OPTIONS = do_HEAD = do_PUT

    def workflow_request(self, data):
        action = data['action']
        state = self.server.workflow
        if action in ('read', 'write', 'diff', 'commit', 'push') and not self.server.authoring:
            self.reply(400, {'ok': False, 'error': 'Action unavailable'})
            return
        content = state['content']
        if action == 'read':
            if data.get('path') != 'workflow.txt':
                self.reply(422, {'ok': False, 'error': 'Protected path'})
                return
            self.reply(200, {'ok': True, 'content': base64.b64encode(content).decode(),
                             'sha256': hashlib.sha256(content).hexdigest()})
        elif action == 'write':
            if data.get('expected_sha256') != hashlib.sha256(content).hexdigest():
                self.reply(422, {'ok': False, 'error': 'Version conflict'})
                return
            state['content'] = base64.b64decode(data['content'], validate=True)
            self.reply(200, {'ok': True, 'sha256': hashlib.sha256(state['content']).hexdigest()})
        elif action == 'diff':
            self.reply(200, {'ok': True, 'head': state['head'], 'snapshot': '2' * 64})
        elif action in ('commit', 'push', 'pull', 'install'):
            job_id = uuid.uuid4().hex
            if action == 'commit': state['head'] = hashlib.sha1(uuid.uuid4().bytes).hexdigest()
            elif action == 'push':
                state['remote_head'], state['remote_content'] = state['head'], state['content']
            elif action == 'pull':
                source = self.server.workflow_source
                state['head'], state['content'] = source['remote_head'], source['remote_content']
            elif action == 'install':
                (self.server.workflow_checkout / 'workflow.txt').write_bytes(content)
            job = {'job_id': job_id, 'project': data['project'], 'action': action,
                   'state': 'succeeded', 'commit': state['head']}
            if action == 'install': job['installer_exit_code'] = 0
            self.server.fixture_jobs[job_id] = job
            self.reply(200, {'ok': True, 'job_id': job_id, 'state': 'queued'})
        else: self.reply(422, {'ok': False, 'error': 'Unsupported workflow action'})

    def files_request(self, data):
        files = self.server.fixture_files
        if data.get('project') == 'blacksheep-bridge':
            files = {'deploy': None, 'deploy/worker.service': b'fixture',
                     'docs': None, 'docs/guide.md': b'fixture', 'public': None,
                     'public/index.php': b'fixture', 'services': None,
                     'services/nested': None, 'services/nested/worker.py': b'fixture'}
        path = data['path']
        action = data['action']
        if not isinstance(path, str) or path.startswith('/') or any(p in ('..', '.git', 'var', 'secrets', '.ssh') or p.startswith('.env') for p in path.split('/')):
            raise ValueError('Protected path')
        if path in ('link-seed/symlink-file', 'link-seed/symlink-dir', 'link-seed/hardlink-file'):
            raise ValueError('Linked path')
        if action == 'mkdir':
            if path in files: raise ValueError('Exists')
            parent = path.rsplit('/', 1)[0] if '/' in path else None
            if parent is not None and (parent not in files or files[parent] is not None): raise ValueError('Parent')
            files[path] = None
            return {'created': True, 'path': path}
        if action == 'write':
            if data.get('create') is True and path in files: raise ValueError('Exists')
            if data.get('create') is not True:
                if path not in files or files[path] is None: raise ValueError('Missing file')
                if data.get('expected_sha256') != hashlib.sha256(files[path]).hexdigest(): raise ValueError('Version conflict')
            if not isinstance(data.get('content'), str) or data.get('encoding', 'utf-8') not in ('base64', 'utf-8'): raise ValueError('Encoding')
            content = base64.b64decode(data['content'], validate=True) if data.get('encoding') == 'base64' else data['content'].encode('utf-8')
            if len(content) > 524288: raise ValueError('Size')
            files[path] = content
            return {'created': data.get('create') is True, 'sha256': hashlib.sha256(content).hexdigest(), 'size': len(content)}
        if action in ('list', 'scan'):
            offset, limit = data.get('offset', 0), data.get('limit', 200)
            if type(offset) is not int or offset < 0 or type(limit) is not int or not 1 <= limit <= 500: raise ValueError('Bounds')
            prefix = path + '/' if path else ''
            children = [(key, value) for key, value in sorted(files.items()) if key.startswith(prefix)]
            depth_cutoff = action == 'scan' and any(key[len(prefix):].count('/') > 20 for key, _ in children)
            if action == 'list': children = [(key, value) for key, value in children if '/' not in key[len(prefix):]]
            else: children = [(key, value) for key, value in children if key[len(prefix):].count('/') <= 20]
            scan_cutoff = len(children) > 10000
            entries = [{'path': key, 'type': 'directory' if value is None else 'file', 'size': None if value is None else len(value)}
                       for key, value in children[:10000]]
            if path == 'link-seed':
                entries += [{'path': path + '/' + name, 'type': 'symlink', 'size': None} for name in ('symlink-file', 'symlink-dir')]
            page = entries[offset:offset+limit]
            more = len(entries) > offset + limit or depth_cutoff or scan_cutoff
            return {'entries': page, 'next_offset': offset+len(page) if more and page else None,
                    'truncated': more, 'scan_limit_reached': scan_cutoff}
        if action == 'read':
            content = files[path]
            return {'path': path, 'encoding': 'base64', 'content': base64.b64encode(content).decode(), 'sha256': hashlib.sha256(content).hexdigest(), 'size': len(content)}
        if action == 'search':
            query, offset = data.get('query'), data.get('offset', 0)
            if not isinstance(query, str) or not query or len(query) > 200: raise ValueError('Query')
            listing = self.files_request({'action': 'scan', 'path': path, 'offset': offset, 'limit': 100})
            matches = []
            for entry in listing['entries']:
                if entry['type'] != 'file': continue
                try: content = files[entry['path']].decode('utf-8')
                except UnicodeError: continue
                for number, line in enumerate(content.splitlines(), 1):
                    if query in line:
                        matches.append({'path': entry['path'], 'line': number, 'text': line[:500]})
                        if len(matches) == 200:
                            return {'matches': matches, 'next_offset': offset, 'truncated': True, 'resume_note': 'Narrow query'}
            return {'matches': matches, 'next_offset': listing['next_offset'], 'truncated': listing['truncated']}

class PlaybookTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        env_patch = mock.patch.dict(os.environ, {'BRIDGE_TEST_JOB_PROJECT': 'acceptance-fixture-jobs', 'BRIDGE_TEST_INSTALL_PROJECTS': json.dumps({
            scenario: {'project': 'acceptance-fixture-install-' + scenario, 'commit': '7' * 40,
                       'state_dir': str(self.root)} for scenario in ('receipt', 'auto_test', 'installer_failure', 'stale_commit', 'no_installer', 'test_failure')}),
            'BRIDGE_TEST_TEST_PROJECTS': json.dumps({
            scenario: {'project': 'acceptance-fixture-test-' + scenario, 'commit': '5' * 40,
                       'state_dir': str(self.root)} for scenario in ('passing', 'failing', 'unsupported')}),
            'BRIDGE_TEST_PULL_PROJECTS': json.dumps({
            scenario: {'project': 'acceptance-fixture-pull-' + scenario,
                       'checkout': '/fixture/pull-' + scenario, 'expected_commit': '3' * 40}
            for scenario in ('clean', 'dirty', 'diverged', 'fetch_failure')}), 'BRIDGE_TEST_PUSH_FAILURE_PROJECTS': json.dumps({
                                                'non_fast_forward': {'project': 'acceptance-fixture-nonfast', 'remote': '/fixture/nonfast.git'},
                                                'authentication_failure': {'project': 'acceptance-fixture-authfailure', 'remote': '/fixture/authfailure.git'}}),
                                                'BRIDGE_TEST_GIT_REMOTE': '/disposable/fixture.git', 'BRIDGE_TEST_TOKEN': 'fixture-token', 'BRIDGE_TEST_ALLOW_FIXTURES': '1',
                                                'BRIDGE_TEST_SCAN_LIMIT_PATH': 'scan-seed', 'BRIDGE_TEST_LINK_FIXTURE': 'link-seed', 'BRIDGE_TEST_GIT_PROJECT': 'acceptance-fixture-git'})
        env_patch.start()
        self.addCleanup(env_patch.stop)
        remote_patch = mock.patch.object(run.subprocess, 'run', side_effect=self.observe_git)
        remote_patch.start()
        self.addCleanup(remote_patch.stop)
        self.server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        self.server.authoring = True
        self.server.failure_codes = {name: code for name, code in (
            ('missing_config', 503), ('invalid_config', 503), ('missing_token', 503),
            ('missing_management_token', 401), ('diagnostic_unavailable', 503),
            ('management_unavailable', 503), ('diagnostic_timeout', 502), ('management_timeout', 502),
            ('malformed_diagnostic', 502), ('malformed_management', 502))}
        self.server.pulled = set()
        self.server.workflow = {'head': 'b' * 40, 'content': b'workflow baseline',
                                'remote_head': 'b' * 40, 'remote_content': b'workflow baseline'}
        self.server.workflow_source = self.server.workflow
        self.server.job_polls = {}
        self.server.receipt_dir = self.root
        self.server.git_committed = False
        self.server.fixture_jobs = {}
        self.server.fixture_files = {'scan-seed': None, **{'scan-seed/f{:05}'.format(i): b'' for i in range(10001)}}
        self.server.fixture_files.update({'link-seed': None, 'link-seed/target.txt': b'acceptance canary'})
        self.server.fixture_files.update({'staged.txt': b'staged change\n', 'unstaged.txt': b'acceptance changed\n', 'untracked.txt': b'new file\n'})
        thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.url = 'http://127.0.0.1:{}/'.format(self.server.server_port)
        self.peer_server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        self.peer_server.authoring = False
        self.peer_server.failure_codes = {}
        self.peer_server.pulled = set()
        self.peer_server.workflow = dict(self.server.workflow)
        self.peer_server.workflow_source = self.server.workflow
        self.peer_server.workflow_checkout = self.root / 'acceptance-fixture-workflow'
        self.peer_server.workflow_checkout.mkdir()
        (self.peer_server.workflow_checkout / 'workflow.txt').write_bytes(b'workflow baseline')
        self.peer_server.job_polls = {}
        self.peer_server.fixture_jobs = {}
        self.peer_server.receipt_dir = self.root / 'peer-state'
        self.peer_server.receipt_dir.mkdir()
        self.peer_server.fixture_files = {}
        threading.Thread(target=self.peer_server.serve_forever, daemon=True).start()
        self.addCleanup(self.peer_server.server_close)
        self.addCleanup(self.peer_server.shutdown)
        isolation = {'project': 'acceptance-fixture-isolation-a', 'other_project': 'acceptance-fixture-isolation-b',
                     'environment': 'dev', 'markers': {name: 'dev:' + name for name in
                        ('acceptance-fixture-isolation-a', 'acceptance-fixture-isolation-b')},
                     'peer': {'url': 'http://127.0.0.1:{}/'.format(self.peer_server.server_port),
                              'environment': 'live', 'token_env': 'BRIDGE_TEST_TOKEN'}}
        isolation_patch = mock.patch.dict(os.environ, {'BRIDGE_TEST_WORKFLOW': json.dumps({
                'project': 'acceptance-fixture-workflow', 'secret_canary': 'fixture-secret-canary-never-exposed',
                'dev': {'url': self.url, 'token_env': 'BRIDGE_TEST_TOKEN'},
                'deployment': {'url': isolation['peer']['url'], 'token_env': 'BRIDGE_TEST_TOKEN'},
                'remote': '/disposable/workflow.git', 'branch': 'main',
                'deployment_checkout': str(self.peer_server.workflow_checkout)}),
            'BRIDGE_TEST_ISOLATION': json.dumps(isolation),
            'BRIDGE_TEST_FAILURE_ENDPOINTS': json.dumps({name: {'url': self.url + 'failure/' + name}
                for name in self.server.failure_codes})})
        isolation_patch.start()
        self.addCleanup(isolation_patch.stop)
        self.hosts = {'dev': {'environment': 'dev', 'url': self.url}, 'live': {'environment': 'live', 'url': self.url}}
        self.book = {'schema_version': 1, 'name': 'fixture', 'inventory': 'inventory.json', 'hosts': 'all', 'tests': 'all', 'keep_details': 2, 'timeout_seconds': 1}
        self.path = self.root / 'book.json'
    def observe_git(self, command, **kwargs):
        if '-C' not in command:
            output = '{}\trefs/heads/main\n'.format(
                self.server.workflow['remote_head'] if '/disposable/workflow.git' in command else '3' * 40)
        else:
            checkout = command[command.index('-C') + 1]
            args = command[command.index('-C') + 2:]
            scenario = remove_prefix(checkout, '/fixture/pull-')
            if args == ['rev-parse', '--show-toplevel']: output = checkout
            elif args == ['symbolic-ref', '--short', 'HEAD']: output = 'main'
            elif args == ['rev-parse', 'HEAD']:
                output = ('3' if scenario == 'clean' and scenario in self.server.pulled else '1') * 40
            elif args == ['status', '--porcelain=v1']: output = ' M canary.txt' if scenario == 'dirty' else ''
            elif args == ['diff', '--binary', 'HEAD']: output = '+local work' if scenario == 'dirty' else ''
            elif args == ['hash-object', '--', 'canary.txt']: output = '2' * 40
            else: raise AssertionError('Unexpected fixture command')
        return subprocess.CompletedProcess(command, 0, stdout=output, stderr='')

    def run_workflow_case(self):
        run.Acceptance.url = self.url
        return unittest.TextTestRunner(stream=io.StringIO()).run(
            unittest.TestSuite([run.Acceptance('test_AT_API_0050_safe_workflow')]))

    def test_complete_workflow(self):
        self.assertTrue(self.run_workflow_case().wasSuccessful())

    def test_workflow_leaked_token_detected(self):
        original = run.Acceptance.request
        def leaked(case, **kwargs):
            status, result = original(case, **kwargs)
            if isinstance(result, dict): result['leaked'] = 'fixture-token'
            return status, result
        with mock.patch.object(run.Acceptance, 'request', leaked):
            self.assertFalse(self.run_workflow_case().wasSuccessful())

    def test_workflow_remote_mismatch_detected(self):
        wrong_tip = subprocess.CompletedProcess(['git', 'ls-remote'], 0,
            stdout='{}\trefs/heads/main\n'.format('0' * 40), stderr='')
        with mock.patch.object(run.subprocess, 'run', return_value=wrong_tip):
            self.assertFalse(self.run_workflow_case().wasSuccessful())

    def test_workflow_wrong_deployed_file_detected(self):
        original = run.Acceptance.wait_job
        def wrong_content(case, project, submission):
            job = original(case, project, submission)
            if job['action'] == 'install':
                (self.peer_server.workflow_checkout / 'workflow.txt').write_bytes(b'wrong deployed bytes')
            return job
        with mock.patch.object(run.Acceptance, 'wait_job', wrong_content):
            self.assertFalse(self.run_workflow_case().wasSuccessful())

    def run_failure_case(self):
        run.Acceptance.url = self.url
        return unittest.TextTestRunner(stream=io.StringIO()).run(
            unittest.TestSuite([run.Acceptance('test_AT_API_0049_backend_failures')]))

    def test_backend_failures(self):
        self.assertTrue(self.run_failure_case().wasSuccessful())

    def test_backend_false_success_detected(self):
        self.server.failure_codes['missing_config'] = 200
        self.assertFalse(self.run_failure_case().wasSuccessful())

    def test_backend_wrong_error_status_detected(self):
        self.server.failure_codes['malformed_management'] = 503
        self.assertFalse(self.run_failure_case().wasSuccessful())

    def run_isolation_case(self):
        run.Acceptance.url = self.url
        return unittest.TextTestRunner(stream=io.StringIO()).run(
            unittest.TestSuite([run.Acceptance('test_AT_API_0047_isolation')]))

    def test_worker_recovery_fixture(self):
        run.Acceptance.url = self.url
        result = unittest.TextTestRunner(stream=io.StringIO()).run(
            unittest.TestSuite([run.Acceptance('test_AT_API_0048_recovery_and_concurrency')]))
        self.assertTrue(result.wasSuccessful())

    def test_worker_commit_conflicts(self):
        run.Acceptance.url = self.url
        result = unittest.TextTestRunner(stream=io.StringIO()).run(
            unittest.TestSuite([run.Acceptance('test_AT_API_0040_commit_conflicts')]))
        self.assertTrue(result.wasSuccessful())

    def test_worker_bypassed_commit_guards_detected(self):
        run.Acceptance.url = self.url
        original = run.importlib.util.spec_from_file_location
        def bypassed(*args, **kwargs):
            spec = original(*args, **kwargs)
            execute = spec.loader.exec_module
            def execute_without_guards(module):
                execute(module)
                module.Manager.commit_files = lambda manager, job: None
            spec.loader.exec_module = execute_without_guards
            return spec
        with mock.patch.object(run.importlib.util, 'spec_from_file_location', side_effect=bypassed):
            result = unittest.TextTestRunner(stream=io.StringIO()).run(
                unittest.TestSuite([run.Acceptance('test_AT_API_0040_commit_conflicts')]))
        self.assertFalse(result.wasSuccessful())

    def test_worker_missing_recovery_detected(self):
        run.Acceptance.url = self.url
        original = run.importlib.util.spec_from_file_location
        def broken_recovery(*args, **kwargs):
            spec = original(*args, **kwargs)
            execute = spec.loader.exec_module
            def execute_without_recovery(module):
                execute(module)
                module.Manager.recover = lambda manager: None
            spec.loader.exec_module = execute_without_recovery
            return spec
        with mock.patch.object(run.importlib.util, 'spec_from_file_location', side_effect=broken_recovery):
            result = unittest.TextTestRunner(stream=io.StringIO()).run(
                unittest.TestSuite([run.Acceptance('test_AT_API_0048_recovery_and_concurrency')]))
        self.assertFalse(result.wasSuccessful())

    def test_isolation_distinct_instances(self):
        self.assertTrue(self.run_isolation_case().wasSuccessful())

    def test_isolation_shared_job_store_detected(self):
        self.peer_server.fixture_jobs = self.server.fixture_jobs
        self.assertFalse(self.run_isolation_case().wasSuccessful())

    def test_isolation_wrong_file_marker_detected(self):
        original = run.Acceptance.management
        def wrong_marker(case, action, **fields):
            status, result = original(case, action, **fields)
            if action == 'read' and status == 200:
                result['content'] = base64.b64encode(b'wrong instance data').decode()
            return status, result
        with mock.patch.object(run.Acceptance, 'management', wrong_marker):
            self.assertFalse(self.run_isolation_case().wasSuccessful())

    def run_job_case(self):
        run.Acceptance.url = self.url
        return unittest.TextTestRunner(stream=io.StringIO()).run(
            unittest.TestSuite([run.Acceptance('test_AT_API_0046_job_lifecycle')]))

    def test_job_lifecycle_both_profiles(self):
        for authoring in (True, False):
            with self.subTest(authoring=authoring):
                self.server.authoring = authoring
                self.assertTrue(self.run_job_case().wasSuccessful())

    def test_job_wrong_project_detected(self):
        original = run.Acceptance.management
        def wrong_project(case, action, **fields):
            status, result = original(case, action, **fields)
            if action == 'status' and status == 200: result['job']['project'] = 'another-project'
            return status, result
        with mock.patch.object(run.Acceptance, 'management', wrong_project):
            self.assertFalse(self.run_job_case().wasSuccessful())

    def test_job_state_regression_detected(self):
        original = run.Acceptance.management
        def regression(case, action, **fields):
            status, result = original(case, action, **fields)
            if action == 'status' and status == 200:
                count = self.server.job_polls[fields['job_id']]
                result['job']['state'] = 'running' if count == 1 else 'queued'
            return status, result
        with mock.patch.object(run.Acceptance, 'management', regression):
            self.assertFalse(self.run_job_case().wasSuccessful())

    def run_install_case(self):
        run.Acceptance.url = self.url
        return unittest.TextTestRunner(stream=io.StringIO()).run(
            unittest.TestSuite([run.Acceptance('test_AT_API_0045_install_pinning')]))

    def test_install_both_profiles(self):
        for authoring in (True, False):
            with self.subTest(authoring=authoring):
                self.server.authoring = authoring
                self.assertTrue(self.run_install_case().wasSuccessful())

    def test_install_wrong_commit_detected(self):
        original = run.Acceptance.wait_job
        def wrong_commit(case, project, submission):
            job = original(case, project, submission)
            if project.endswith('-auto_test'): job['commit'] = '9' * 40
            return job
        with mock.patch.object(run.Acceptance, 'wait_job', wrong_commit):
            self.assertFalse(self.run_install_case().wasSuccessful())

    def test_install_failure_false_success_detected(self):
        original = run.Acceptance.wait_job
        def false_success(case, project, submission):
            job = original(case, project, submission)
            if project.endswith('-installer_failure'): job['state'] = 'succeeded'
            return job
        with mock.patch.object(run.Acceptance, 'wait_job', false_success):
            self.assertFalse(self.run_install_case().wasSuccessful())

    def test_install_missing_auto_receipt_detected(self):
        original = run.Acceptance.wait_job
        def missing(case, project, submission):
            job = original(case, project, submission)
            if project.endswith('-auto_test'):
                for receipt in self.root.glob('tested-*.json'): receipt.unlink()
            return job
        with mock.patch.object(run.Acceptance, 'wait_job', missing):
            self.assertFalse(self.run_install_case().wasSuccessful())

    def run_test_case(self):
        run.Acceptance.url = self.url
        return unittest.TextTestRunner(stream=io.StringIO()).run(
            unittest.TestSuite([run.Acceptance('test_AT_API_0044_standalone_test')]))

    def test_standalone_both_profiles(self):
        for authoring in (True, False):
            with self.subTest(authoring=authoring):
                self.server.authoring = authoring
                self.assertTrue(self.run_test_case().wasSuccessful())

    def test_standalone_missing_receipt_detected(self):
        original = run.Acceptance.wait_job
        def without_receipt(case, project, submission):
            job = original(case, project, submission)
            if project.endswith('-passing'):
                for receipt in self.root.glob('tested-*.json'): receipt.unlink()
            return job
        with mock.patch.object(run.Acceptance, 'wait_job', without_receipt):
            self.assertFalse(self.run_test_case().wasSuccessful())

    def test_standalone_failed_receipt_detected(self):
        original = run.Acceptance.wait_job
        def false_receipt(case, project, submission):
            job = original(case, project, submission)
            if project.endswith('-failing'):
                (self.root / ('tested-' + project + '-' + '5' * 40 + '.json')).write_text('{}')
            return job
        with mock.patch.object(run.Acceptance, 'wait_job', false_receipt):
            self.assertFalse(self.run_test_case().wasSuccessful())

    def test_standalone_wrong_commit_detected(self):
        original = run.Acceptance.wait_job
        def wrong_commit(case, project, submission):
            job = original(case, project, submission)
            if project.endswith('-passing'):
                receipt = self.root / ('tested-' + project + '-' + '5' * 40 + '.json')
                recorded = json.loads(receipt.read_text())
                recorded['commit'] = '6' * 40
                receipt.write_text(json.dumps(recorded))
            return job
        with mock.patch.object(run.Acceptance, 'wait_job', wrong_commit):
            self.assertFalse(self.run_test_case().wasSuccessful())

    def run_pull_case(self):
        run.Acceptance.url = self.url
        return unittest.TextTestRunner(stream=io.StringIO()).run(
            unittest.TestSuite([run.Acceptance('test_AT_API_0043_git_pull')]))

    def test_pull_both_profiles(self):
        for authoring in (True, False):
            with self.subTest(authoring=authoring):
                self.server.authoring = authoring
                self.server.pulled.clear()
                self.assertTrue(self.run_pull_case().wasSuccessful())

    def test_pull_false_success_is_detected(self):
        def unchanged(command, **kwargs):
            result = self.observe_git(command, **kwargs)
            if command[-2:] == ['rev-parse', 'HEAD']: result.stdout = '1' * 40
            return result
        with mock.patch.object(run.subprocess, 'run', side_effect=unchanged):
            self.assertFalse(self.run_pull_case().wasSuccessful())

    def test_pull_lost_work_is_detected(self):
        def lost(command, **kwargs):
            result = self.observe_git(command, **kwargs)
            if '/fixture/pull-dirty' in command and 'dirty' in self.server.pulled and 'hash-object' in command:
                result.stdout = '9' * 40
            return result
        with mock.patch.object(run.subprocess, 'run', side_effect=lost):
            self.assertFalse(self.run_pull_case().wasSuccessful())

    def write(self):
        (self.root / 'inventory.json').write_text(json.dumps({'schema_version': 1, 'hosts': self.hosts}))
        self.path.write_text(json.dumps(self.book))
    def run_book(self, include_live=False):
        self.write()
        with contextlib.redirect_stdout(io.StringIO()):
            return execute(self.path, self.root / 'results', include_live)
    def test_configured_verification_failure_still_runs_all_api_cases(self):
        self.book['verification'] = {'tests': 'all'}
        with mock.patch('play.verify', return_value=1) as verification:
            self.assertEqual(self.run_book(), 1)
        verification.assert_called_once()
        report = json.loads(next((self.root / 'results' / 'summaries').glob('*.json')).read_text())
        self.assertEqual(len(report['tests']), case_count())
        combined = json.loads(next((self.root / 'results' / 'playbooks').glob('*.json')).read_text())
        self.assertEqual(combined['verification_exit_status'], 1)
        self.assertFalse(combined['successful'])

    def test_all_cases_default_dev(self):
        self.assertEqual(self.run_book(), 0)
        report = json.loads(next((self.root / 'results' / 'summaries').glob('*.json')).read_text())
        self.assertEqual(len(report['tests']), case_count())
        self.assertTrue(all(row['outcome'] in ('passed', 'skipped') for row in report['tests']))
        self.assertEqual(sum(row['outcome'] == 'skipped' for row in report['tests']), 1)
        summary = json.loads(next((self.root / 'results' / 'playbooks').glob('*.json')).read_text())
        self.assertEqual(summary['excluded_hosts'], ['live'])
    def test_include_live_and_separate_history(self):
        self.assertEqual(self.run_book(True), 0)
        self.assertEqual(len(list((self.root / 'results' / 'summaries').glob('*.json'))), 2)
    def test_unreachable_host_continues(self):
        self.hosts = {'offline': {'environment': 'dev', 'url': 'http://127.0.0.1:0/'}, **self.hosts}
        self.assertEqual(self.run_book(), 1)
        report = json.loads(next((self.root / 'results' / 'playbooks').glob('*.json')).read_text())
        self.assertEqual(report['hosts'][0]['counts']['error'], case_count())
        self.assertEqual(report['hosts'][1]['counts']['passed'] + report['hosts'][1]['counts']['skipped'], case_count())
    def test_select_test_and_host(self):
        self.book.update(hosts=['dev'], tests=['AT-API-0002'])
        self.assertEqual(self.run_book(), 0)
        report = json.loads(next((self.root / 'results' / 'summaries').glob('*.json')).read_text())
        self.assertEqual([r['test_id'] for r in report['tests']], ['AT-API-0002'])
    def test_unknown_id_rejected(self):
        self.book['tests'] = ['AT-API-9999']; self.write()
        with self.assertRaises(ValueError): plan(self.path)
    def test_unknown_host_rejected(self):
        self.book['hosts'] = ['missing']; self.write()
        with self.assertRaises(ValueError): plan(self.path)
    def test_placeholder_rejected(self):
        self.hosts['dev']['url'] = 'https://YOUR-DEV-HOST/'; self.write()
        with self.assertRaises(ValueError): plan(self.path)
    def test_bad_options_rejected(self):
        for field, value in [('keep_details', 0), ('timeout_seconds', -1), ('timeout_seconds', float('nan'))]:
            with self.subTest(field=field, value=value):
                original = self.book[field]; self.book[field] = value; self.write()
                with self.assertRaises(ValueError): plan(self.path)
                self.book[field] = original
    def test_retention_and_regression(self):
        self.book['tests'] = ['AT-API-0001']
        self.assertEqual(self.run_book(), 0)
        # Same endpoint now returns an invalid discovery identity.
        original = Handler.do_GET
        try:
            Handler.do_GET = lambda server: server.reply(200, {'ok': False})
            self.assertEqual(self.run_book(), 1)
        finally: Handler.do_GET = original
        reports = sorted((self.root / 'results' / 'summaries').glob('*.json'))
        self.assertTrue(json.loads(reports[-1].read_text())['tests'][0]['regression'])
        self.assertEqual(self.run_book(), 0)
        self.assertEqual(len(list((self.root / 'results' / 'summaries').glob('*.json'))), 3)
        self.assertEqual(len(list((self.root / 'results' / 'details').glob('*.json'))), 2)

    def grouped(self):
        self.book.update(schema_version=2, default_group='mixed', groups={
            'hosts': {'both': ['dev', 'live']},
            'tests': {'health': ['AT-API-0001', 'AT-API-0002'], 'nested': ['@health', 'AT-API-0001']}},
            recipes={'dev': [{'hosts': ['dev'], 'tests': ['@nested']}],
                     'mixed': [{'group': 'dev'}, {'hosts': ['live'], 'tests': ['AT-API-0006']}],
                     'all': [{'hosts': 'all', 'tests': 'all'}]})

    def test_nested_groups_mixed_pairs_and_run_id(self):
        self.grouped()
        self.assertEqual(self.run_book(True), 0)
        root = self.root / 'results'
        combined = json.loads(next((root / 'playbooks').glob('*.json')).read_text())
        self.assertEqual(len(combined['plan']), 3)
        self.assertEqual([r['counts']['passed'] for r in combined['hosts']], [2, 1])
        for folder in ('summaries', 'details'):
            for path in (root / folder).glob('*.json'):
                report = json.loads(path.read_text())
                self.assertEqual(report['run_id'], combined['run_id'])
                self.assertTrue(all(t['run_id'] == combined['run_id'] and t['host_id'] == report['host_id'] for t in report['tests']))
        self.assertEqual(self.run_book(True), 0)
        ids = [json.loads(p.read_text())['run_id'] for p in (root / 'playbooks').glob('*.json')]
        self.assertEqual(len(set(ids)), 2)

    def test_recipe_overlap_deduplicated(self):
        self.grouped()
        self.book['recipes']['mixed'].append({'group': 'dev'})
        self.write()
        _, targets, _, _, _, _ = plan(self.path, True)
        self.assertEqual([len(h['_test_names']) for _, h in targets], [2, 1])

    def test_cycles_and_unknown_group_rejected(self):
        for groups, selection in [({'a': ['@b'], 'b': ['@a']}, ['@a']), ({}, ['@missing'])]:
            with self.assertRaises(ValueError):
                expand(selection, {'AT-API-0001': ''}, groups)
        self.grouped()
        self.book['recipes']['dev'] = [{'group': 'mixed'}]
        self.write()
        with self.assertRaises(ValueError): plan(self.path, True)

    def test_all_future_hosts_and_dry_run(self):
        self.grouped()
        self.hosts['extra'] = {'environment': 'staging', 'url': self.url}
        self.write()
        _, targets, _, _, _, _ = plan(self.path, True, 'all')
        self.assertEqual(len(targets), 3)
        self.assertTrue(all(len(h['_test_names']) == case_count() for _, h in targets))
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(execute(self.path, self.root / 'dry', True, 'all', True), 0)
        self.assertFalse((self.root / 'dry').exists())

    def test_subtest_failures_record_one_case(self):
        class Probe(unittest.TestCase):
            def test_AT_API_9999_probe(self):
                for value in (1, 2):
                    with self.subTest(value=value):
                        self.fail('expected fixture failure')
        result = unittest.TextTestRunner(stream=io.StringIO(), resultclass=history.RecordedResult).run(
            unittest.defaultTestLoader.loadTestsFromTestCase(Probe))
        self.assertFalse(result.wasSuccessful())
        self.assertEqual(len(result.records), 1)
        self.assertEqual(result.records[0]['outcome'], 'failed')

    def test_live_files_denied(self):
        self.server.authoring = False
        run.Acceptance.url = self.url
        result = unittest.TextTestRunner(stream=io.StringIO(), resultclass=history.RecordedResult).run(
            unittest.TestSuite([run.Acceptance('test_AT_API_0036_live_file_denial')]))
        self.assertTrue(result.wasSuccessful())
        self.assertEqual(result.records[0]['outcome'], 'passed')

    def test_push_remote_mismatch_fails(self):
        self.server.git_committed = True
        run.Acceptance.url = self.url
        wrong_tip = subprocess.CompletedProcess(['git', 'ls-remote'], 0,
            stdout='{}\trefs/heads/main\n'.format('4' * 40), stderr='')
        with mock.patch.object(run.subprocess, 'run', return_value=wrong_tip):
            result = unittest.TextTestRunner(stream=io.StringIO(), resultclass=history.RecordedResult).run(
                unittest.TestSuite([run.Acceptance('test_AT_API_0041_git_push')]))
        self.assertFalse(result.wasSuccessful())
        self.assertEqual(result.records[0]['outcome'], 'failed')

    def test_live_git_actions_denied(self):
        self.server.authoring = False
        run.Acceptance.url = self.url
        result = unittest.TextTestRunner(stream=io.StringIO(), resultclass=history.RecordedResult).run(
            unittest.TestSuite([run.Acceptance('test_AT_API_0042_push_failures')]))
        self.assertTrue(result.wasSuccessful())
        self.assertEqual(result.records[0]['outcome'], 'passed')

class ConsoleOutputTests(unittest.TestCase):
    def test_alignment_color_alias_and_failure(self):
        from play import ConsoleTable
        import re
        output = io.StringIO()
        table = ConsoleTable([('long-hostname.example', {'alias': 'dev'})], 'always', output)
        table.header()
        table.row('long-hostname.example', 'test_AT_API_0001_discovery', 'passed')
        table.row('long-hostname.example', 'test_AT_API_0002_php_health', 'failed', 'AssertionError: unavailable')
        text = output.getvalue()
        self.assertIn('\033[32m', text)
        self.assertIn('\033[31m', text)
        lines = re.sub(r'\x1b\[[0-9;]*m', '', text).splitlines()
        self.assertEqual(lines[2].index('OK'), lines[3].index('FAIL'))
        self.assertTrue(lines[2].startswith('dev '))
        self.assertIn('AssertionError: unavailable', text)

    def test_plain_output_and_long_values(self):
        from play import ConsoleTable
        output = io.StringIO()
        key = 'x' * 100
        table = ConsoleTable([(key, {})], 'never', output)
        table.row(key, 'test_AT_API_0001_discovery', 'skipped', 'token missing')
        self.assertNotIn('\033', output.getvalue())
        self.assertIn('...', output.getvalue())
        self.assertIn('SKIP', output.getvalue())

class CredentialSafetyTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.config = self.root / 'instance.json'
        self.secret = 'synthetic-test-secret-8f29'
        folder = self.root / 'secrets/blacksheep-bridge'
        folder.mkdir(parents=True)
        (folder / 'token').write_text(self.secret)
        self.config.write_text(json.dumps({'api_url': 'http://dev.local/', 'secrets_root': str(self.root / 'secrets')}))

    def test_auto_load_and_endpoint_binding(self):
        with mock.patch.dict(os.environ, {}, clear=True), mock.patch.object(run.Acceptance, 'instance_config', self.config), mock.patch.object(run.Acceptance, 'url', 'http://dev.local/'):
            case = run.Acceptance('test_AT_API_0001_discovery')
            self.assertEqual(case.authenticated_headers()['X-Bridge-Token'], self.secret)
            self.assertEqual(case.authenticated_headers(True)['X-Bridge-Deploy-Token'], self.secret)
            case.url = 'http://other.local/'
            with self.assertRaisesRegex(AssertionError, 'does not match'):
                case.authenticated_headers()

    def test_explicit_environment_wins(self):
        with mock.patch.dict(os.environ, {'BRIDGE_TEST_TOKEN': 'explicit-secret'}), mock.patch.object(run.Acceptance, 'instance_config', self.config):
            self.assertEqual(run.Acceptance().authenticated_headers()['X-Bridge-Token'], 'explicit-secret')

    def test_failed_assertion_console_and_reports_are_redacted(self):
        import history
        history.register_secret(self.secret)
        secret = self.secret
        class LeakingCase(unittest.TestCase):
            def test_AT_API_9999_leak(self):
                self.fail('server echoed ' + secret)
        output = io.StringIO()
        result = unittest.TextTestRunner(stream=output, verbosity=2, resultclass=history.RecordedResult).run(unittest.TestSuite([LeakingCase('test_AT_API_9999_leak')]))
        self.assertNotIn(secret, output.getvalue())
        self.assertIn('[REDACTED]', output.getvalue())
        history.save_report(self.root / 'results', 'dev', 'http://dev.local/', None, result)
        for path in (self.root / 'results').rglob('*.json'):
            self.assertNotIn(secret, path.read_text())
        self.assertIn('[REDACTED]', next((self.root / 'results/details').glob('*.json')).read_text())

    def test_console_wrapper_and_nested_metadata(self):
        import history
        import sys
        history.register_secret(self.secret)
        @history.secure_output
        def emit():
            print('response: ' + self.secret)
            print('error: ' + self.secret, file=sys.stderr)
        output = io.StringIO()
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
            emit()
        self.assertNotIn(self.secret, output.getvalue())
        self.assertEqual(history.redact({'nested': [self.secret]}), {'nested': ['[REDACTED]']})

class Python38CompatibilityTests(unittest.TestCase):
    def test_prefix_removal_preserves_nonmatching_strings(self):
        self.assertEqual(remove_prefix('/failure/timeout', '/failure/'), 'timeout')
        self.assertEqual(remove_prefix('/other/failure/', '/failure/'), '/other/failure/')
        self.assertEqual(remove_prefix('repeat-repeat-value', 'repeat-'), 'repeat-value')
        self.assertEqual(remove_prefix('abc', ''), 'abc')

class VerificationTableTests(unittest.TestCase):
    def test_table_counts_failures_subtests_skips_and_report(self):
        from play import verify
        class Sample(unittest.TestCase):
            def test_pass(self): pass
            def test_fail(self): self.fail('expected diagnostic')
            def test_skip(self): self.skipTest('not configured')
            def test_subtest(self):
                with self.subTest(value=1): self.assertEqual(1, 2)
        with tempfile.TemporaryDirectory() as root:
            output = io.StringIO()
            suite = unittest.TestLoader().loadTestsFromTestCase(Sample)
            with contextlib.redirect_stdout(output):
                status = verify(root, 'always', suite)
            self.assertEqual(status, 1)
            text = output.getvalue()
            self.assertIn('HOST', text)
            self.assertIn('VFY-0001', text)
            self.assertIn('\033[32m', text)
            self.assertIn('\033[31m', text)
            self.assertIn('1 OK, 2 failed, 0 errors, 1 skipped', text)
            report = json.loads(next((Path(root) / 'verification').glob('*.json')).read_text())
            self.assertEqual(len(report['tests']), 4)
            self.assertTrue(all('source_id' in row for row in report['tests']))

class RegistryTests(unittest.TestCase):
    def test_catalog_registry_matches_executable_checks(self):
        from play import verification_catalog
        import sys
        def sources(suite):
            for item in suite:
                if isinstance(item, unittest.TestSuite):
                    for source in sources(item): yield source
                else: yield item.id()
        suite = unittest.TestLoader().loadTestsFromModule(sys.modules[__name__])
        self.assertEqual(set(verification_catalog()), set(sources(suite)))
        book = json.loads(Path(__file__).with_name('all-tests.json').read_text())
        implemented = {'-'.join(name.split('_')[1:4]) for name in unittest.TestLoader().getTestCaseNames(run.Acceptance)}
        self.assertEqual(set(book['groups']['tests']['all']), implemented)
        self.assertEqual(len(book['groups']['tests']['all']), len(implemented))
        self.assertEqual(book['verification'], {'tests': 'all'})

if __name__ == '__main__': unittest.main()
