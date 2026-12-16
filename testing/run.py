#!/usr/bin/env python3
"""Read-only HTTP acceptance cases. Python standard library only."""
import argparse
import base64
import hashlib
import importlib.util
from html.parser import HTMLParser
import json
import os
import sys
import subprocess
import tempfile
import threading
import time
import unittest
import uuid
from pathlib import Path
from history import RecordedResult, save_report, register_secret, secure_output
import urllib.error
import urllib.parse
import urllib.request

class DetailsParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.active = False
        self.parts = []

    def handle_starttag(self, tag, attrs):
        if self.active:
            raise AssertionError('HTML markup inside escaped response details')
        if tag == 'pre' and dict(attrs).get('id') == 'details':
            self.active = True

    def handle_endtag(self, tag):
        if tag == 'pre':
            self.active = False

    def handle_data(self, data):
        if self.active:
            self.parts.append(data)


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None

class Acceptance(unittest.TestCase):
    url = ''
    timeout = 10
    token_env = 'BRIDGE_TEST_TOKEN'
    fixture_cleanup_root = None
    instance_config = Path(__file__).resolve().parents[1] / 'var/config/instance.json'

    def authenticated_headers(self, management=False):
        token = os.environ.get(self.token_env)
        if not token and self.token_env == 'BRIDGE_TEST_TOKEN':
            config_path = self.instance_config
            if config_path.is_file():
                try:
                    config = json.loads(config_path.read_text(encoding='utf-8'))
                    # Only use a local instance credential for its own configured endpoint.
                    if config.get('api_url', '').rstrip('/') != self.url.rstrip('/'):
                        self.fail('Local instance endpoint does not match test endpoint; supply an explicit token environment variable')
                    secret_path = Path(config['secrets_root']) / 'blacksheep-bridge' / 'token'
                    if not secret_path.is_absolute() or secret_path.is_symlink():
                        self.fail('Local token file must be absolute and not a symlink')
                    token = secret_path.read_text(encoding='utf-8').strip()
                except (OSError, ValueError, KeyError, TypeError):
                    self.fail('Cannot load token from local instance configuration')
        if not token:
            self.fail('Authenticated case requires environment variable ' + self.token_env + ' or a matching local instance configuration')
        register_secret(token)
        return {'X-Bridge-Deploy-Token' if management else 'X-Bridge-Token': token}

    def management(self, action, **fields):
        return self.request(method='POST', headers=self.authenticated_headers(True), body={'action': action, **fields})

    def wait_job(self, project, submission):
        self.assertIs(submission.get('ok'), True)
        job_id = submission.get('job_id', '')
        self.assertRegex(job_id, r'^[0-9a-f]{32}$')
        self.assertIn(submission.get('state'), ('queued', 'running'))
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            status, result = self.management('status', project=project, job_id=job_id)
            self.assertEqual(status, 200)
            self.assertIs(result.get('ok'), True)
            job = result['job']
            self.assertEqual(job.get('job_id'), job_id)
            self.assertEqual(job.get('project'), project)
            self.assertIn(job.get('state'), ('queued', 'running', 'succeeded', 'failed', 'interrupted'))
            if job['state'] in ('succeeded', 'failed', 'interrupted'):
                return job
            time.sleep(0.1)
        self.fail('Fixture job did not reach a terminal state within 30 seconds')

    def git_project(self, action='git_status', selected_project=None):
        status, discovery = self.request()
        self.assertEqual(status, 200)
        actions = next(r['actions'] for r in discovery['requests'] if r.get('header') == 'X-Bridge-Deploy-Token')
        if action not in actions:
            self.skipTest('Git authoring case unavailable on this instance')
        project = selected_project or os.environ.get('BRIDGE_TEST_GIT_PROJECT')
        if not project or not project.startswith('acceptance-fixture-'):
            self.fail('Set BRIDGE_TEST_GIT_PROJECT to a registered disposable acceptance-fixture-* repository')
        if os.environ.get('BRIDGE_TEST_ALLOW_FIXTURES') != '1':
            self.fail('Git fixture cases require BRIDGE_TEST_ALLOW_FIXTURES=1')
        status, result = self.management('projects')
        self.assertEqual(status, 200)
        registered = [p for p in result['projects'] if p['project'] == project]
        self.assertEqual(len(registered), 1, 'Disposable project must be registered before the test')
        self.assertIn(action, registered[0]['actions'])
        return project, registered[0]

    def fixture(self):
        if hasattr(self, '_fixture'):
            return self._fixture
        status, discovery = self.request()
        self.assertEqual(status, 200)
        actions = next(r['actions'] for r in discovery['requests'] if r.get('header') == 'X-Bridge-Deploy-Token')
        if not {'mkdir', 'write', 'list', 'read'} <= set(actions):
            self.skipTest('Filesystem fixture cases require authoring capabilities; unavailable on this instance')
        if os.environ.get('BRIDGE_TEST_ALLOW_FIXTURES') != '1':
            self.fail('Set BRIDGE_TEST_ALLOW_FIXTURES=1 to create disposable acceptance-fixture directories on authoring hosts')
        root = 'acceptance-fixture-' + uuid.uuid4().hex
        status, result = self.management('mkdir', path=root)
        self.assertEqual(status, 200)
        self.assertIs(result.get('created'), True)
        if self.fixture_cleanup_root is not None:
            from fixtures import cleanup_created_folder
            self.addCleanup(cleanup_created_folder, self.fixture_cleanup_root, root)
        status, result = self.management('mkdir', path=root + '/nested')
        self.assertEqual(status, 200)
        self.assertIs(result.get('created'), True)
        files = {'text.txt': 'acceptance-marker café\nacceptance-marker second\n'.encode('utf-8'),
                 'binary.bin': bytes(range(256)), 'empty.txt': b'', 'nested/inside.txt': b'acceptance-marker nested\n'}
        for name, content in files.items():
            status, result = self.management('write', path=root + '/' + name, create=True,
                encoding='base64', content=base64.b64encode(content).decode('ascii'))
            self.assertEqual(status, 200)
            self.assertIs(result.get('created'), True)
            self.assertEqual(result.get('sha256'), hashlib.sha256(content).hexdigest())
        self._fixture = root, files
        return self._fixture

    def request(self, method='GET', query=None, body=None, headers=None, html=False):
        url = self.url + ('?' + urllib.parse.urlencode(query) if query else '')
        headers = {'Accept': 'text/html' if html else 'application/json', **(headers or {})}
        data = None
        if body is not None:
            data = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode('utf-8')
            headers['Content-Type'] = 'application/json'
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            response = urllib.request.build_opener(NoRedirect).open(req, timeout=self.timeout)
        except urllib.error.HTTPError as error:
            response = error
        with response:
            status = response.code
            self.last_headers = response.headers
            self.assertEqual(response.headers.get_content_type(), 'text/html' if html else 'application/json')
            raw = response.read(1048577)
        self.assertLessEqual(len(raw), 1048576, 'Response exceeds 1 MiB')
        if method == 'HEAD':
            self.assertEqual(raw, b'')
            return status, None
        if html:
            return status, raw.decode('utf-8')
        result = json.loads(raw)
        self.assertIsInstance(result, dict)
        return status, result

    def rejected(self, status, result, expected):
        self.assertEqual(status, expected)
        self.assertIs(result.get('ok'), False)
        self.assertIsInstance(result.get('error'), str)
        self.assertTrue(result['error'])

    def test_AT_API_0001_discovery(self):
        status, result = self.request()
        self.assertEqual(status, 200)
        self.assertIs(result.get('ok'), True)
        self.assertEqual(result.get('api'), 'Blacksheep Bridge')
        self.assertIn('GET', [result['diagnostics']['method']])
        self.assertIsInstance(result.get('requests'), list)

    def test_AT_API_0002_php_health(self):
        status, result = self.request(query={'test': 'php'})
        self.assertEqual(status, 200)
        self.assertIs(result.get('ok'), True)
        self.assertEqual(result.get('service'), 'blacksheep-bridge-php')

    def test_AT_API_0003_unknown_diagnostic(self):
        self.rejected(*self.request(query={'test': 'acceptance_nonexistent'}), 400)

    def test_AT_API_0004_invalid_view(self):
        self.rejected(*self.request(query={'view': 'acceptance_invalid'}), 400)

    def test_AT_API_0005_missing_token(self):
        self.rejected(*self.request(method='POST', body={'operation': 'echo', 'message': 'acceptance'}), 401)

    def test_AT_API_0006_unsupported_method(self):
        self.rejected(*self.request(method='PUT'), 405)

    def test_AT_API_0007_socket(self):
        status, result = self.request(query={'test': 'socket'})
        self.assertEqual(status, 200)
        self.assertIs(result.get('ok'), True)
        self.assertEqual(result.get('scope'), 'Socket connectivity only; Python response not tested')
        steps = [row['step'] for row in result['trace'] if row.get('ok') is True]
        self.assertIn('python_socket_connected', steps)
        self.assertNotIn('python_echo_verified', steps)

    def verified_echo(self, diagnostic, message):
        status, result = self.request(query={'test': diagnostic, 'message': message})
        self.assertEqual(status, 200)
        self.assertIs(result.get('ok'), True)
        self.assertEqual(result.get('service'), 'blacksheep-bridge-python')
        self.assertEqual(result.get('message'), message)
        steps = [row['step'] for row in result['trace'] if row.get('ok') is True]
        expected = ['php_reached', 'request_validated', 'message_validated',
                    'python_socket_connected', 'request_sent_to_python',
                    'python_response_received', 'python_echo_verified']
        positions = [steps.index(step) for step in expected]
        self.assertEqual(positions, sorted(positions))

    def test_AT_API_0008_full_chain(self):
        self.verified_echo('chain', 'Acceptance full chain — George')

    def test_AT_API_0009_ping(self):
        self.verified_echo('ping', 'Acceptance ping')

    def test_AT_API_0010_status(self):
        self.verified_echo('status', 'Acceptance status')

    def test_AT_API_0011_get_echo(self):
        self.verified_echo('echo', 'George & Sophie: café + ação / 雪')

    def test_AT_API_0012_html_view(self):
        status, page = self.request(query={'view': 'html'}, html=True)
        self.assertEqual(status, 200)
        self.assertIn('Bridge diagnostics', page)
        parser = DetailsParser()
        parser.feed(page)
        self.assertEqual(json.loads(''.join(parser.parts))['api'], 'Blacksheep Bridge')
        message = '<script id="acceptance-probe">not executable</script>& café'
        status, page = self.request(query={'view': 'html', 'test': 'echo', 'message': message}, html=True)
        self.assertEqual(status, 200)
        self.assertNotIn(message, page)
        parser = DetailsParser()
        parser.feed(page)
        self.assertEqual(json.loads(''.join(parser.parts))['message'], message)

    def test_AT_API_0013_discovery_contract(self):
        status, result = self.request(query={'view': 'json'})
        self.assertEqual(status, 200)
        self.assertIs(result.get('ok'), True)
        self.assertEqual(result.get('api'), 'Blacksheep Bridge')
        self.assertIsInstance(result.get('version'), str)
        self.assertTrue(result['version'])
        self.assertIn(result.get('environment'), ('dev', 'development', 'live', 'production', 'test', 'staging'))
        self.assertEqual(result.get('deployment_endpoint'), self.url)
        self.assertEqual(result['authentication']['diagnostic_header'], 'X-Bridge-Token')
        self.assertEqual(result['authentication']['deployment_header'], 'X-Bridge-Deploy-Token')
        requests = result['requests']
        self.assertIsInstance(requests, list)
        self.assertTrue(requests)
        management = [r for r in requests if r.get('header') == 'X-Bridge-Deploy-Token']
        self.assertEqual(len(management), 1)
        self.assertEqual(management[0]['environment'], result['environment'])
        self.assertIsInstance(management[0]['actions'], list)
        trace = result['trace']
        self.assertTrue(trace)
        self.assertEqual(trace[0]['step'], 'php_reached')
        self.assertTrue(all(r.get('ok') is True for r in trace))
        self.assertNotIn('python_echo_verified', [r['step'] for r in trace])

    def test_AT_API_0014_message_boundaries(self):
        for message in ('', 'a' * 1000, 'é' * 500, '雪' * 333 + 'a'):
            with self.subTest(bytes=len(message.encode('utf-8'))):
                self.verified_echo('echo', message)
        for message in ('a' * 1001, 'é' * 501):
            with self.subTest(rejected_bytes=len(message.encode('utf-8'))):
                self.rejected(*self.request(query={'test': 'echo', 'message': message}), 400)

    def test_AT_API_0015_malformed_parameters(self):
        queries = ({'test[]': 'php'}, {'view[]': 'json'},
                   {'test': 'echo', 'message[]': 'bad'})
        for query in queries:
            with self.subTest(query=query):
                self.rejected(*self.request(query=query), 400)

    def test_AT_API_0016_http_methods(self):
        for method in ('DELETE', 'PATCH', 'OPTIONS'):
            with self.subTest(method=method):
                self.rejected(*self.request(method=method), 405)
                self.assertEqual({v.strip() for v in self.last_headers.get('Allow', '').split(',')}, {'GET', 'POST'})
        status, _ = self.request(method='HEAD')
        self.assertEqual(status, 405)
        self.assertEqual({v.strip() for v in self.last_headers.get('Allow', '').split(',')}, {'GET', 'POST'})

    def test_AT_API_0017_invalid_diagnostic_token(self):
        status, result = self.request(method='POST', headers={'X-Bridge-Token': 'acceptance-invalid-' + uuid.uuid4().hex},
                                      body={'operation': 'echo', 'message': 'Must not reach Python'})
        self.rejected(status, result, 401)
        self.assertNotIn('token_validated', [r['step'] for r in result.get('trace', [])])
        self.assertNotIn('python_socket_connected', [r['step'] for r in result.get('trace', [])])

    def test_AT_API_0018_invalid_management_token(self):
        status, discovery = self.request()
        self.assertEqual(status, 200)
        transport = discovery['transport']
        blocked_http = (urllib.parse.urlsplit(self.url).scheme == 'http'
                        and transport['https_required_for_deployment'] is True)
        status, result = self.request(method='POST',
            headers={'X-Bridge-Deploy-Token': 'acceptance-invalid-' + uuid.uuid4().hex},
            body={'action': 'projects'})
        self.rejected(status, result, 403 if blocked_http else 401)
        steps = [r['step'] for r in result.get('trace', [])]
        self.assertNotIn('deployment_token_validated', steps)
        self.assertNotIn('deployment_socket_connected', steps)
        self.assertNotIn('job_id', result)

    def test_AT_API_0019_authenticated_echo(self):
        message = 'Authenticated echo — café & ação'
        status, result = self.request(method='POST', headers=self.authenticated_headers(),
                                      body={'operation': 'echo', 'message': message})
        self.assertEqual(status, 200)
        self.assertIs(result.get('ok'), True)
        self.assertEqual(result.get('service'), 'blacksheep-bridge-python')
        self.assertEqual(result.get('message'), message)
        steps = [r['step'] for r in result['trace'] if r.get('ok') is True]
        self.assertIn('token_validated', steps)
        self.assertIn('python_response_received', steps)

    def test_AT_API_0020_invalid_authenticated_requests(self):
        bodies = (b'{invalid', b'null', b'[]', b'"string"', {},
                  {'operation': 'echo', 'message': 42},
                  {'operation': 'echo', 'message': None},
                  {'operation': 'echo', 'message': ['invalid']},
                  {'operation': 'echo', 'message': 'a' * 1001},
                  {'operation': 'unknown', 'message': 'acceptance'})
        headers = self.authenticated_headers()
        for index, body in enumerate(bodies):
            with self.subTest(example=index):
                self.rejected(*self.request(method='POST', headers=headers, body=body), 400)

    def test_AT_API_0021_request_size_limits(self):
        def sized(prefix, length):
            suffix = b'"}'
            return prefix + b'a' * (length - len(prefix) - len(suffix)) + suffix
        prefix = b'{"operation":"echo","message":"size check","padding":"'
        status, result = self.request(method='POST', headers=self.authenticated_headers(), body=sized(prefix, 8192))
        self.assertEqual(status, 200)
        self.assertEqual(result.get('message'), 'size check')
        self.rejected(*self.request(method='POST', headers=self.authenticated_headers(), body=sized(prefix, 8193)), 413)
        prefix = b'{"action":"acceptance_nonexistent","padding":"'
        for size, expected in ((786432, 400), (786433, 413)):
            with self.subTest(management_bytes=size):
                self.rejected(*self.request(method='POST', headers=self.authenticated_headers(True), body=sized(prefix, size)), expected)

    def test_AT_API_0022_allowed_commands(self):
        status, discovery = self.request()
        self.assertEqual(status, 200)
        advertised = [r for r in discovery['requests'] if r.get('operation') == 'command']
        headers = self.authenticated_headers()
        if not advertised:
            self.rejected(*self.request(method='POST', headers=headers, body={'operation': 'command', 'command': 'pwd'}), 403)
            return
        commands = advertised[0]['required']['command']
        self.assertEqual(set(commands), {'pwd', 'whoami', 'uname -s', 'python3 --version'})
        for command in commands:
            with self.subTest(command=command):
                status, result = self.request(method='POST', headers=headers, body={'operation': 'command', 'command': command})
                self.assertEqual(status, 200)
                self.assertIs(result.get('ok'), True)
                self.assertEqual(result.get('service'), 'blacksheep-bridge-python')
                self.assertEqual(result.get('operation'), 'command')
                self.assertEqual(result.get('command'), command)
                self.assertEqual(result.get('exit_code'), 0)
                self.assertEqual(result.get('stderr'), '')
                self.assertIsInstance(result.get('stdout'), str)
                self.assertTrue(result['stdout'].strip())
                if command == 'pwd': self.assertTrue(result['stdout'].strip().startswith('/'))
                if command == 'python3 --version': self.assertRegex(result['stdout'], r'^Python 3\.')

    def test_AT_API_0023_command_restrictions(self):
        status, discovery = self.request()
        self.assertEqual(status, 200)
        enabled = any(r.get('operation') == 'command' for r in discovery['requests'])
        commands = ('pwd; printf acceptance_probe', 'whoami && pwd', '$(pwd)',
                    'uname -s | cat', 'python3 --version\nwhoami', '', ['pwd'], None)
        for index, command in enumerate(commands):
            with self.subTest(example=index):
                status, result = self.request(method='POST', headers=self.authenticated_headers(),
                                              body={'operation': 'command', 'command': command})
                self.rejected(status, result, 400 if enabled else 403)
                steps = [r['step'] for r in result.get('trace', [])]
                self.assertNotIn('diagnostic_command_executed', steps)
                self.assertNotIn('request_sent_to_python', steps)
        if not enabled:
            self.rejected(*self.request(method='POST', headers=self.authenticated_headers(),
                                         body={'operation': 'command', 'command': 'pwd'}), 403)

    def test_AT_API_0024_project_discovery(self):
        status, discovery = self.request()
        self.assertEqual(status, 200)
        management = next(r for r in discovery['requests'] if r.get('header') == 'X-Bridge-Deploy-Token')
        status, result = self.request(method='POST', headers=self.authenticated_headers(True), body={'action': 'projects'})
        self.assertEqual(status, 200)
        self.assertIs(result.get('ok'), True)
        self.assertEqual(result.get('environment'), discovery['environment'])
        self.assertEqual(result.get('default_project'), 'blacksheep-bridge')
        projects = result['projects']
        self.assertIsInstance(projects, list)
        names = [p['project'] for p in projects]
        self.assertIn('blacksheep-bridge', names)
        self.assertNotIn('secrets', names)
        self.assertEqual(len(names), len(set(names)))
        for project in projects:
            self.assertRegex(project['project'], r'^[a-z0-9][a-z0-9_-]*$')
            self.assertIsInstance(project.get('branch'), str)
            self.assertTrue(project['branch'])
            self.assertEqual(project.get('environments'), [discovery['environment']])
            self.assertIsInstance(project.get('actions'), list)
            self.assertTrue(set(project['actions']) <= set(management['actions']))

    def test_AT_API_0025_management_validation(self):
        headers = self.authenticated_headers(True)
        for body in (b'{invalid', b'null', b'[]', {}, {'action': 'acceptance_unknown'}):
            with self.subTest(body_type=type(body).__name__):
                status, result = self.request(method='POST', headers=headers, body=body)
                self.rejected(status, result, 400)
                self.assertNotIn('job_id', result)

        rejected = ({'action': 'projects', 'environment': 'acceptance-wrong-environment'},
                    {'action': 'status', 'project': 'acceptance-unregistered', 'job_id': '0' * 32},
                    {'action': 'status', 'job_id': 'not-a-job-id'},
                    {'action': 'status', 'job_id': None})
        for body in rejected:
            with self.subTest(action=body['action']):
                status, result = self.request(method='POST', headers=headers, body=body)
                self.rejected(status, result, 422)
                self.assertNotIn('job_id', result)


    def test_AT_API_0026_folder_listing(self):
        root, _ = self.fixture()
        expected = {root + '/' + name for name in ('binary.bin', 'empty.txt', 'nested', 'text.txt')}
        found, offset = [], 0
        while True:
            status, result = self.management('list', path=root, offset=offset, limit=2)
            self.assertEqual(status, 200)
            self.assertIs(result.get('ok'), True)
            found.extend(entry['path'] for entry in result['entries'])
            nxt = result['next_offset']
            if nxt is None:
                self.assertIs(result['truncated'], False)
                break
            self.assertGreater(nxt, offset)
            self.assertLessEqual(nxt, len(expected))
            offset = nxt
        self.assertEqual(set(found), expected)
        self.assertEqual(len(found), len(set(found)))
        for offset, limit in ((-1, 2), (0, 0), (0, 501), (True, 2)):
            with self.subTest(offset=offset, limit=limit):
                self.rejected(*self.management('list', path=root, offset=offset, limit=limit), 422)

    def test_AT_API_0027_recursive_scan(self):
        """Scan existing repository folders without creating test data."""
        project = 'blacksheep-bridge'
        def pages(action, path):
            found, offset, seen_offsets = [], 0, set()
            while True:
                self.assertNotIn(offset, seen_offsets, 'Pagination repeated an offset')
                seen_offsets.add(offset)
                status, result = self.management(action, project=project, path=path, offset=offset, limit=200)
                self.assertEqual(status, 200)
                self.assertIs(result.get('ok'), True)
                entries = result.get('entries')
                self.assertIsInstance(entries, list)
                self.assertLessEqual(len(entries), 200)
                for entry in entries:
                    value = entry.get('path')
                    self.assertIsInstance(value, str)
                    self.assertFalse(value.startswith('/') or '..' in value.split('/'))
                    if path:
                        self.assertTrue(value.startswith(path + '/'), 'Scan returned a path outside the selected folder')
                    self.assertIn(entry.get('type'), ('file', 'directory', 'symlink'))
                found.extend(entries)
                nxt = result.get('next_offset')
                if nxt is None:
                    self.assertIs(result.get('truncated'), False, 'Scan ended without a continuation for truncated data')
                    break
                self.assertIs(type(nxt), int)
                self.assertGreater(nxt, offset)
                offset = nxt
            paths = [entry['path'] for entry in found]
            self.assertEqual(len(paths), len(set(paths)), 'Duplicate paths across pages')
            return found
        folders = [entry['path'] for entry in pages('list', '') if entry['type'] == 'directory']
        if not folders:
            self.skipTest('No existing repository folders to scan')
        for folder in folders:
            with self.subTest(folder=folder):
                direct = pages('list', folder)
                scanned = pages('scan', folder)
                self.assertTrue({entry['path'] for entry in direct} <= {entry['path'] for entry in scanned},
                                'Recursive scan omitted directly listed entries')


    def test_AT_API_0028_file_reads(self):
        root, files = self.fixture()
        for name, expected in files.items():
            with self.subTest(file=name):
                path = root + '/' + name
                status, result = self.management('read', path=path)
                self.assertEqual(status, 200)
                self.assertIs(result.get('ok'), True)
                self.assertEqual(result.get('path'), path)
                self.assertEqual(result.get('encoding'), 'base64')
                self.assertEqual(base64.b64decode(result['content'], validate=True), expected)
                self.assertEqual(result.get('size'), len(expected))
                self.assertEqual(result.get('sha256'), hashlib.sha256(expected).hexdigest())


    def test_AT_API_0029_search(self):
        root, _ = self.fixture()
        expected = {(root + '/text.txt', 1), (root + '/text.txt', 2), (root + '/nested/inside.txt', 1)}
        for i in range(105):
            path = root + '/page-{:03}.txt'.format(i)
            status, _ = self.management('write', path=path, create=True, content='acceptance-marker page')
            self.assertEqual(status, 200)
            expected.add((path, 1))
        matches, offset = [], 0
        while True:
            status, result = self.management('search', path=root, query='acceptance-marker', offset=offset)
            self.assertEqual(status, 200)
            for row in result['matches']:
                self.assertIn('acceptance-marker', row['text'])
                self.assertLessEqual(len(row['text']), 500)
                matches.append((row['path'], row['line']))
            nxt = result['next_offset']
            if nxt is None:
                self.assertIs(result['truncated'], False)
                break
            self.assertGreater(nxt, offset)
            self.assertLess(nxt, 200)
            offset = nxt
        self.assertEqual(set(matches), expected)
        self.assertEqual(len(matches), len(expected))
        for query in ('', 'x' * 201, None, ['invalid']):
            with self.subTest(query_type=type(query).__name__):
                self.rejected(*self.management('search', path=root, query=query), 422)
        cap_path = root + '/many-matches.txt'
        status, _ = self.management('write', path=cap_path, create=True, content='cap-marker\n' * 201)
        self.assertEqual(status, 200)
        status, result = self.management('search', path=root, query='cap-marker')
        self.assertEqual(status, 200)
        self.assertEqual(len(result['matches']), 200)
        self.assertIs(result['truncated'], True)
        self.assertIsInstance(result.get('resume_note'), str)


    def test_AT_API_0030_directory_creation(self):
        root, _ = self.fixture()
        path = root + '/new-directory'
        status, result = self.management('mkdir', path=path)
        self.assertEqual(status, 200)
        self.assertIs(result.get('created'), True)
        self.assertEqual(result.get('path'), path)
        status, listing = self.management('list', path=root)
        self.assertEqual(status, 200)
        self.assertIn({'path': path, 'type': 'directory', 'size': None}, listing['entries'])
        self.rejected(*self.management('mkdir', path=path), 422)
        self.rejected(*self.management('mkdir', path=root + '/missing-parent/child'), 422)
        self.rejected(*self.management('mkdir', path=root + '/text.txt/child'), 422)


    def test_AT_API_0031_file_creation(self):
        root, _ = self.fixture()
        for name, encoding, content, expected in (
                ('created-text.txt', 'utf-8', 'ação café', 'ação café'.encode('utf-8')),
                ('created-binary.bin', 'base64', 'AP8Q', b'\x00\xff\x10'),
                ('created-empty.txt', 'utf-8', '', b'')):
            with self.subTest(file=name):
                path = root + '/' + name
                status, result = self.management('write', path=path, create=True, encoding=encoding, content=content)
                self.assertEqual(status, 200)
                self.assertIs(result.get('created'), True)
                self.assertEqual(result.get('sha256'), hashlib.sha256(expected).hexdigest())
                self.rejected(*self.management('write', path=path, create=True, content='must not overwrite'), 422)
                status, result = self.management('read', path=path)
                self.assertEqual(status, 200)
                self.assertEqual(base64.b64decode(result['content'], validate=True), expected)


    def test_AT_API_0032_versioned_update(self):
        root, _ = self.fixture()
        path = root + '/text.txt'
        status, original = self.management('read', path=path)
        self.assertEqual(status, 200)
        content = 'Updated atomically — ação\n'
        digest = hashlib.sha256(content.encode('utf-8')).hexdigest()
        status, result = self.management('write', path=path, expected_sha256=original['sha256'], content=content)
        self.assertEqual(status, 200)
        self.assertIs(result.get('created'), False)
        self.assertEqual(result.get('sha256'), digest)
        self.assertEqual(result.get('size'), len(content.encode('utf-8')))
        status, updated = self.management('read', path=path)
        self.assertEqual(status, 200)
        self.assertEqual(base64.b64decode(updated['content'], validate=True), content.encode('utf-8'))
        self.assertEqual(updated['sha256'], digest)
        status, listing = self.management('list', path=root)
        self.assertEqual(status, 200)
        self.assertFalse(any('/.bridge-write-' in r['path'] for r in listing['entries']))


    def test_AT_API_0033_write_conflicts(self):
        root, files = self.fixture()
        path = root + '/text.txt'
        expected = files['text.txt']
        digest = hashlib.sha256(expected).hexdigest()
        for extra in ({}, {'expected_sha256': None}, {'expected_sha256': 'invalid'}, {'expected_sha256': '0' * 64}):
            with self.subTest(version=extra.get('expected_sha256', 'missing')):
                self.rejected(*self.management('write', path=path, content='must not overwrite', **extra), 422)
                status, result = self.management('read', path=path)
                self.assertEqual(status, 200)
                self.assertEqual(base64.b64decode(result['content'], validate=True), expected)
                self.assertEqual(result['sha256'], digest)
        status, _ = self.management('write', path=path, expected_sha256=digest, content='new version')
        self.assertEqual(status, 200)
        self.rejected(*self.management('write', path=path, expected_sha256=digest, content='stale writer'), 422)
        status, result = self.management('read', path=path)
        self.assertEqual(status, 200)
        self.assertEqual(base64.b64decode(result['content'], validate=True), b'new version')


    def test_AT_API_0034_file_limits(self):
        root, _ = self.fixture()
        content = bytes(range(256)) * 2048
        path = root + '/boundary.bin'
        status, result = self.management('write', path=path, create=True, encoding='base64', content=base64.b64encode(content).decode('ascii'))
        self.assertEqual(status, 200)
        self.assertEqual(result.get('size'), 524288)
        status, result = self.management('read', path=path)
        self.assertEqual(status, 200)
        self.assertEqual(result['size'], 524288)
        self.assertEqual(result['sha256'], hashlib.sha256(content).hexdigest())
        self.assertEqual(hashlib.sha256(base64.b64decode(result['content'], validate=True)).hexdigest(), result['sha256'])
        invalid = (('base64', base64.b64encode(content + b'x').decode('ascii')),
                   ('utf-8', 'é' * 262145), ('base64', '%%%notbase64'), ('unknown', 'text'), ('utf-8', None))
        for i, (encoding, value) in enumerate(invalid):
            target = root + '/invalid-{}'.format(i)
            with self.subTest(example=i):
                self.rejected(*self.management('write', path=target, create=True, encoding=encoding, content=value), 422)
                self.rejected(*self.management('read', path=target), 422)
        self.rejected(*self.management('write', path=path, expected_sha256=result['sha256'], encoding='base64',
                                       content=base64.b64encode(content + b'x').decode('ascii')), 422)
        status, final = self.management('read', path=path)
        self.assertEqual(status, 200)
        self.assertEqual(final['sha256'], hashlib.sha256(content).hexdigest())


    def test_AT_API_0035_path_protection(self):
        root, _ = self.fixture()
        blocked = ('../acceptance-outside', '/acceptance-outside', root + '/../outside',
                   root + '/.git/config', root + '/var/data', root + '/secrets/token',
                   root + '/.ssh/key', root + '/.env', root + '/.env.local')
        link_root = os.environ.get('BRIDGE_TEST_LINK_FIXTURE')
        if not link_root:
            self.fail('Set BRIDGE_TEST_LINK_FIXTURE to an isolated directory containing target.txt, symlink-file, symlink-dir and hardlink-file')
        status, original = self.management('read', path=link_root + '/target.txt')
        self.assertEqual(status, 200)
        status, listing = self.management('list', path=link_root)
        self.assertEqual(status, 200)
        links = {r['path']: r['type'] for r in listing['entries']}
        self.assertEqual(links.get(link_root + '/symlink-file'), 'symlink')
        self.assertEqual(links.get(link_root + '/symlink-dir'), 'symlink')
        blocked += (link_root + '/symlink-file', link_root + '/symlink-dir', link_root + '/hardlink-file')
        for path in blocked:
            for action in ('read', 'write', 'list', 'scan', 'search', 'mkdir'):
                with self.subTest(path=path, action=action):
                    status, result = self.management(action, path=path, content='must not write',
                        expected_sha256=original['sha256'], query='acceptance')
                    self.rejected(status, result, 422)
        status, final = self.management('read', path=link_root + '/target.txt')
        self.assertEqual(status, 200)
        self.assertEqual(final['sha256'], original['sha256'])
        self.assertEqual(final['content'], original['content'])


    def test_AT_API_0036_live_file_denial(self):
        status, discovery = self.request()
        self.assertEqual(status, 200)
        if discovery['environment'] not in ('live', 'production'):
            self.skipTest('Live filesystem denial applies only to live/production instances')
        management = next(r for r in discovery['requests'] if r.get('header') == 'X-Bridge-Deploy-Token')
        actions = ('list', 'scan', 'read', 'search', 'write', 'mkdir')
        self.assertFalse(set(actions) & set(management['actions']))
        probe = 'acceptance-denial-probe-' + uuid.uuid4().hex
        for action in actions:
            with self.subTest(action=action):
                status, result = self.management(action, path=probe, query='acceptance', content='denial probe', create=True)
                self.rejected(status, result, 400)
                self.assertNotIn('deployment_socket_connected', [r['step'] for r in result.get('trace', [])])


    def test_AT_API_0037_git_status(self):
        fixture_project = os.environ.get('BRIDGE_TEST_GIT_PROJECT')
        local = None
        if fixture_project:
            project, entry = self.git_project()
        else:
            project = 'blacksheep-bridge'
            status, registry = self.management('projects')
            self.assertEqual(status, 200)
            self.assertIs(registry.get('ok'), True)
            entries = [p for p in registry['projects'] if p['project'] == project]
            self.assertEqual(len(entries), 1)
            entry = entries[0]
            if 'git_status' not in entry['actions']:
                self.skipTest('Git status is unavailable on this instance')
            config_path = Path(self.instance_config)
            if config_path.is_file():
                config = json.loads(config_path.read_text(encoding='utf-8'))
                if config.get('api_url', '').rstrip('/') == self.url.rstrip('/'):
                    local = Path(config['application_root'])
        def snapshot():
            def git(*args):
                return subprocess.check_output(['git', '--literal-pathspecs', '-c', 'core.hooksPath=/dev/null',
                    '-c', 'core.fsmonitor=false', '-C', str(local), *args], text=True, timeout=10).strip()
            return (git('rev-parse', 'HEAD'), git('symbolic-ref', '--short', 'HEAD'),
                    git('status', '--porcelain=v1', '--untracked-files=normal'))
        before = snapshot() if local else None
        status, result = self.management('git_status', project=project)
        self.assertEqual(status, 200)
        self.assertIs(result.get('ok'), True)
        self.assertEqual(result.get('project'), project)
        self.assertRegex(result.get('head', ''), r'^[0-9a-f]{40}$')
        self.assertIs(result.get('truncated'), False)
        self.assertIsInstance(entry['branch'], str)
        self.assertTrue(entry['branch'])
        self.assertIsInstance(result.get('status'), str)
        for line in result['status'].splitlines():
            self.assertGreaterEqual(len(line), 4)
            self.assertEqual(line[2], ' ')
            self.assertTrue(all(c in ' MADRCU?!T' for c in line[:2]))
            self.assertTrue(line[3:])
        if before is not None:
            self.assertEqual(snapshot(), before, 'Repository changed while checking status; rerun')
            self.assertEqual(result['head'], before[0], 'API HEAD differs from Git')
            self.assertEqual(entry['branch'], before[1], 'API branch differs from Git')
            self.assertEqual(result['status'], before[2], 'API changed-file status differs from Git')
        if fixture_project:
            codes = {line[3:]: line[:2] for line in result['status'].splitlines()}
            self.assertEqual(codes.get('staged.txt'), 'M ')
            self.assertEqual(codes.get('unstaged.txt'), ' M')
            self.assertEqual(codes.get('untracked.txt'), '??')


    def test_AT_API_0038_git_diff(self):
        project, _ = self.git_project('diff')
        paths = ['unstaged.txt', 'untracked.txt']
        status, review = self.management('diff', project=project, paths=paths)
        self.assertEqual(status, 200)
        self.assertIs(review.get('ok'), True)
        self.assertEqual(review['paths'], sorted(paths))
        self.assertRegex(review.get('head', ''), r'^[0-9a-f]{40}$')
        self.assertRegex(review.get('snapshot', ''), r'^[0-9a-f]{64}$')
        self.assertIs(review.get('truncated'), False)
        self.assertIn('unstaged.txt', review['unstaged'])
        self.assertIn('untracked.txt', review['untracked'])
        self.assertNotIn('staged.txt', review['paths'])
        for path in paths:
            status, read = self.management('read', project=project, path=path)
            self.assertEqual(status, 200)
            content = base64.b64decode(read['content'], validate=True)
            self.assertEqual(review['file_versions'][path], hashlib.sha256(content).hexdigest())
            blob = b'blob ' + str(len(content)).encode() + b'\x00' + content
            self.assertEqual(review['file_blobs'][path], hashlib.sha1(blob).hexdigest())
        status, repeated = self.management('diff', project=project, paths=paths)
        self.assertEqual(status, 200)
        self.assertEqual(repeated['snapshot'], review['snapshot'])
        for selection in (None, [], ['.'], ['../outside'], ['/absolute'], ['.git/config']):
            with self.subTest(paths=selection):
                self.rejected(*self.management('diff', project=project, paths=selection), 422)


    def test_AT_API_0039_scoped_commit(self):
        project, _ = self.git_project('commit')
        paths = ['staged.txt', 'unstaged.txt', 'untracked.txt']
        status, review = self.management('diff', project=project, paths=paths)
        self.assertEqual(status, 200)
        status, submission = self.management('commit', project=project, paths=paths,
            expected_head=review['head'], expected_snapshot=review['snapshot'],
            message='Acceptance fixture scoped commit', author={'name': 'Bridge Acceptance', 'email': 'acceptance@example.invalid'})
        self.assertEqual(status, 200)
        job = self.wait_job(project, submission)
        self.assertEqual(job.get('state'), 'succeeded')
        self.assertEqual(job.get('action'), 'commit')
        self.assertRegex(job.get('commit', ''), r'^[0-9a-f]{40}$')
        self.assertNotEqual(job['commit'], review['head'])
        self.assertEqual(job['parameters']['paths'], paths)
        self.assertEqual(job['parameters']['author'], {'name': 'Bridge Acceptance', 'email': 'acceptance@example.invalid'})
        status, after = self.management('diff', project=project, paths=paths)
        self.assertEqual(status, 200)
        self.assertEqual(after['head'], job['commit'])
        self.assertEqual(after['status'], '')
        self.assertEqual(after['staged'], '')
        self.assertEqual(after['unstaged'], '')
        self.assertEqual(after['untracked'], [])
        self.assertEqual(after['file_versions'], review['file_versions'])


    def test_AT_API_0040_commit_conflicts(self):
        status, discovery = self.request()
        self.assertEqual(status, 200)
        self.assertIs(discovery.get('ok'), True)
        source = Path(__file__).resolve().parents[1] / 'services' / 'deploy_manager.py'
        spec = importlib.util.spec_from_file_location('bridge_acceptance_commit_worker', source)
        worker = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(worker)
        case = self
        class FixtureManager(worker.Manager):
            scenario = ''
            def git_at(self, repo, *args):
                process = subprocess.Popen(['git', '--literal-pathspecs', '-c', 'core.hooksPath=/dev/null',
                    '-c', 'commit.gpgsign=false', '-C', str(repo), *args],
                    stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                    text=True, env={**os.environ, 'GIT_TERMINAL_PROMPT': '0'})
                stdout, stderr = process.communicate(timeout=10)
                case.assertEqual(process.returncode, 0, 'Disposable Git fixture command failed: ' + stderr)
                return stdout.strip()
            def git(self, *args):
                case.assertNotIn('commit', args, 'Conflict protection attempted a commit')
                if args[:2] == ('add', '--'):
                    if self.scenario == 'staging_race':
                        (self.repo / 'selected.txt').write_text('changed during staging\n')
                    elif self.scenario == 'unexpected_staging':
                        self.git_at(self.repo, 'add', '--', 'unrelated.txt')
                return self.git_at(self.repo, *args)
        cases = {'stale_head': 'review is stale', 'stale_snapshot': 'review is stale',
                 'prior_staging': 'Other staged files', 'unexpected_staging': 'Unexpected staged paths',
                 'staging_race': 'Files changed while staging'}
        for scenario, error in cases.items():
            with self.subTest(scenario=scenario), tempfile.TemporaryDirectory(prefix='bridge-acceptance-commit-') as temporary:
                repo = Path(temporary) / 'acceptance-fixture-commit'
                repo.mkdir()
                config = {'repository': str(repo), 'environment': 'dev', 'permissions': ['commit', 'status'],
                          'origin': str(Path(temporary) / 'origin.git'), 'branch': 'main'}
                manager = FixtureManager(config, Path(temporary) / 'state')
                manager.git_at(repo, 'init')
                manager.git_at(repo, 'symbolic-ref', 'HEAD', 'refs/heads/main')
                manager.git_at(repo, 'remote', 'add', 'origin', config['origin'])
                manager.git_at(repo, 'config', 'user.name', 'Acceptance Fixture')
                manager.git_at(repo, 'config', 'user.email', 'acceptance@example.invalid')
                for name in ('selected.txt', 'unrelated.txt'):
                    (repo / name).write_text('initial\n')
                manager.git_at(repo, 'add', '--', 'selected.txt', 'unrelated.txt')
                manager.git_at(repo, 'commit', '-m', 'Disposable fixture baseline')
                before_head = manager.git_at(repo, 'rev-parse', 'HEAD')
                (repo / 'selected.txt').write_text('reviewed selection\n')
                (repo / 'unrelated.txt').write_text('unrelated work must survive\n')
                if scenario == 'prior_staging': manager.git_at(repo, 'add', '--', 'unrelated.txt')
                staged_before = manager.git_at(repo, 'ls-files', '--stage', '--', 'unrelated.txt')
                review = manager.snapshot(['selected.txt'])
                request = {'paths': ['selected.txt'], 'expected_head': review['head'],
                           'expected_snapshot': review['snapshot'], 'message': 'must be refused',
                           'author': {'name': 'Acceptance Fixture', 'email': 'acceptance@example.invalid'}}
                if scenario == 'stale_head': request['expected_head'] = '0' * 40
                if scenario == 'stale_snapshot': request['expected_snapshot'] = '0' * 64
                manager.scenario = scenario
                job = {'parameters': request}
                with self.assertRaisesRegex(ValueError, error): manager.commit_files(job)
                self.assertNotIn('commit', job)
                self.assertEqual(manager.git_at(repo, 'rev-parse', 'HEAD'), before_head)
                self.assertEqual((repo / 'unrelated.txt').read_text(), 'unrelated work must survive\n')
                expected_selected = 'changed during staging\n' if scenario == 'staging_race' else 'reviewed selection\n'
                self.assertEqual((repo / 'selected.txt').read_text(), expected_selected)
                if scenario != 'unexpected_staging':
                    self.assertEqual(manager.git_at(repo, 'ls-files', '--stage', '--', 'unrelated.txt'), staged_before)


    def test_AT_API_0041_git_push(self):
        project, entry = self.git_project('push')
        remote = os.environ.get('BRIDGE_TEST_GIT_REMOTE')
        if not remote or remote.startswith('-'):
            self.fail('Set BRIDGE_TEST_GIT_REMOTE to the disposable fixture remote, visible from the runner')
        parsed = urllib.parse.urlsplit(remote)
        if parsed.password or (parsed.scheme == 'https' and parsed.username) or (parsed.scheme and parsed.scheme not in ('file', 'ssh', 'https')):
            self.fail('Use a credential-free file/SSH/HTTPS fixture remote')
        status, review = self.management('diff', project=project, paths=['staged.txt', 'unstaged.txt', 'untracked.txt'])
        self.assertEqual(status, 200)
        head = review['head']
        self.assertRegex(head, r'^[0-9a-f]{40}$')
        status, submission = self.management('push', project=project, expected_head=head)
        self.assertEqual(status, 200)
        job = self.wait_job(project, submission)
        self.assertEqual(job.get('action'), 'push')
        self.assertEqual(job.get('state'), 'succeeded')
        self.assertEqual(job.get('commit'), head)
        branch = entry['branch']
        self.assertRegex(branch, r'^[A-Za-z0-9][A-Za-z0-9._/-]*$')
        env = {**os.environ, 'GIT_TERMINAL_PROMPT': '0', 'GIT_ALLOW_PROTOCOL': 'file:ssh:https'}
        try:
            observed = subprocess.run(['git', 'ls-remote', '--heads', remote, 'refs/heads/' + branch],
                capture_output=True, text=True, timeout=30, env=env)
        except (OSError, subprocess.TimeoutExpired):
            self.fail('Unable to inspect disposable remote with git ls-remote')
        self.assertEqual(observed.returncode, 0, 'Disposable remote verification failed')
        tips = [line.split() for line in observed.stdout.splitlines()]
        self.assertIn([head, 'refs/heads/' + branch], tips, 'Remote branch does not match the pushed commit')


    def test_AT_API_0042_push_failures(self):
        status, discovery = self.request()
        self.assertEqual(status, 200)
        actions = next(r['actions'] for r in discovery['requests'] if r.get('header') == 'X-Bridge-Deploy-Token')
        if discovery['environment'] in ('live', 'production'):
            for action in ('diff', 'commit', 'push', 'test'):
                self.assertNotIn(action, actions)
                self.rejected(*self.management(action, paths=['acceptance-denial-probe'], expected_head='0' * 40,
                    expected_snapshot='0' * 64, message='must be denied', commit='0' * 40), 400)
            return
        project, _ = self.git_project('push')
        status, review = self.management('diff', project=project, paths=['staged.txt', 'unstaged.txt', 'untracked.txt'])
        self.assertEqual(status, 200)
        wrong_head = ('0' if review['head'][0] != '0' else '1') * 40
        status, submitted = self.management('push', project=project, expected_head=wrong_head)
        self.assertEqual(status, 200)
        job = self.wait_job(project, submitted)
        self.assertEqual(job.get('state'), 'failed')
        self.assertIsInstance(job.get('error'), str)
        self.assertIn('HEAD changed', job['error'])
        scenarios = json.loads(os.environ.get('BRIDGE_TEST_PUSH_FAILURE_PROJECTS', '{}'))
        self.assertIsInstance(scenarios, dict)
        self.assertEqual(set(scenarios), {'non_fast_forward', 'authentication_failure'},
                         'Set BRIDGE_TEST_PUSH_FAILURE_PROJECTS to two registered disposable failure fixtures')
        for scenario, fixture in scenarios.items():
            with self.subTest(scenario=scenario):
                self.assertIsInstance(fixture, dict)
                fixture_project, entry = self.git_project('push', fixture.get('project'))
                remote = fixture.get('remote', '')
                parsed = urllib.parse.urlsplit(remote)
                self.assertTrue(remote and not remote.startswith('-'))
                self.assertFalse(parsed.password or (parsed.scheme == 'https' and parsed.username))
                self.assertIn(parsed.scheme, ('', 'file', 'ssh', 'https'))
                def observe():
                    result = subprocess.run(['git', 'ls-remote', '--heads', remote, 'refs/heads/' + entry['branch']],
                        capture_output=True, text=True, timeout=30,
                        env={**os.environ, 'GIT_TERMINAL_PROMPT': '0', 'GIT_ALLOW_PROTOCOL': 'file:ssh:https'})
                    self.assertEqual(result.returncode, 0, 'Fixture remote must allow independent read-only observation')
                    self.assertTrue(result.stdout.strip())
                    return result.stdout.strip()
                remote_before = observe()
                status, state = self.management('git_status', project=fixture_project)
                self.assertEqual(status, 200)
                head = state['head']
                status, submitted = self.management('push', project=fixture_project, expected_head=head)
                self.assertEqual(status, 200)
                job = self.wait_job(fixture_project, submitted)
                self.assertEqual(job.get('state'), 'failed')
                self.assertIsInstance(job.get('error'), str)
                self.assertTrue(job['error'])
                if scenario == 'non_fast_forward':
                    self.assertRegex(job['error'].lower(), r'non.fast.forward|fetch first|rejected')
                else:
                    self.assertRegex(job['error'].lower(), r'permission denied|authentication|could not read|access denied')
                status, after = self.management('git_status', project=fixture_project)
                self.assertEqual(status, 200)
                self.assertEqual(after['head'], head)
                self.assertEqual(observe(), remote_before, 'Rejected push changed the remote branch')


    def test_AT_API_0043_git_pull(self):
        fixtures = json.loads(os.environ.get('BRIDGE_TEST_PULL_PROJECTS', '{}'))
        self.assertEqual(set(fixtures), {'clean', 'dirty', 'diverged', 'fetch_failure'},
                         'Set BRIDGE_TEST_PULL_PROJECTS to four disposable pull fixtures')
        for scenario, fixture in fixtures.items():
            with self.subTest(scenario=scenario):
                project, entry = self.git_project('pull', fixture.get('project'))
                checkout = fixture.get('checkout')
                self.assertTrue(isinstance(checkout, str) and Path(checkout).is_absolute(),
                                'Fixture checkout must be independently readable from the runner')
                def git(*args):
                    result = subprocess.run(['git', '--literal-pathspecs', '-c', 'core.fsmonitor=false',
                        '-C', checkout, *args], capture_output=True, text=True, timeout=30,
                        env={**os.environ, 'GIT_TERMINAL_PROMPT': '0'})
                    self.assertEqual(result.returncode, 0, 'Independent fixture observation failed')
                    return result.stdout.strip()
                def observe():
                    return (git('rev-parse', 'HEAD'), git('status', '--porcelain=v1'),
                            git('diff', '--binary', 'HEAD'), git('hash-object', '--', 'canary.txt'))
                self.assertEqual(git('rev-parse', '--show-toplevel'), checkout)
                self.assertEqual(git('symbolic-ref', '--short', 'HEAD'), entry['branch'])
                before = observe()
                self.assertRegex(before[0], r'^[0-9a-f]{40}$')
                if scenario == 'dirty':
                    self.assertTrue(before[1], 'Dirty fixture must contain local changes')
                else:
                    self.assertEqual(before[1], '', 'Fixture must start clean')
                target = fixture.get('expected_commit', '')
                if scenario == 'clean':
                    self.assertRegex(target, r'^[0-9a-f]{40}$')
                    self.assertNotEqual(before[0], target, 'Clean fixture must require a real update')
                status, submission = self.management('pull', project=project)
                self.assertEqual(status, 200)
                job = self.wait_job(project, submission)
                self.assertEqual(job.get('action'), 'pull')
                after = observe()
                self.assertEqual(git('symbolic-ref', '--short', 'HEAD'), entry['branch'])
                if scenario == 'clean':
                    self.assertEqual(job.get('state'), 'succeeded')
                    self.assertEqual(job.get('previous_commit'), before[0])
                    self.assertEqual(job.get('commit'), target)
                    self.assertEqual(after[0], target)
                    self.assertEqual(after[1], '')
                else:
                    self.assertEqual(job.get('state'), 'failed')
                    self.assertIsInstance(job.get('error'), str)
                    self.assertTrue(job['error'])
                    self.assertEqual(after, before, 'Failed pull changed HEAD or fixture work')


    def test_AT_API_0044_standalone_test(self):
        status, discovery = self.request()
        self.assertEqual(status, 200)
        if discovery['environment'] in ('live', 'production'):
            self.rejected(*self.management('test', commit='0' * 40), 400)
            return
        fixtures = json.loads(os.environ.get('BRIDGE_TEST_TEST_PROJECTS', '{}'))
        self.assertEqual(set(fixtures), {'passing', 'failing', 'unsupported'},
                         'Set BRIDGE_TEST_TEST_PROJECTS to three disposable test projects')
        for scenario, fixture in fixtures.items():
            with self.subTest(scenario=scenario):
                project, _ = self.git_project('test' if scenario != 'unsupported' else 'pull', fixture.get('project'))
                commit = fixture.get('commit', '')
                self.assertRegex(commit, r'^[0-9a-f]{40}$')
                if scenario == 'unsupported':
                    self.rejected(*self.management('test', project=project, commit=commit), 422)
                    continue
                state_dir = fixture.get('state_dir', '')
                self.assertTrue(state_dir and Path(state_dir).is_absolute())
                receipt = Path(state_dir) / ('tested-' + project + '-' + commit + '.json')
                self.assertFalse(receipt.exists(), 'Reseed fixture: receipt must not predate this test')
                status, submission = self.management('test', project=project, commit=commit)
                self.assertEqual(status, 200)
                job = self.wait_job(project, submission)
                self.assertEqual(job.get('action'), 'test')
                self.assertEqual(job.get('requested_commit'), commit)
                if scenario == 'passing':
                    self.assertEqual(job.get('state'), 'succeeded')
                    self.assertEqual(job.get('commit'), commit)
                    self.assertEqual(job.get('tests'), 'passed')
                    recorded = json.loads(receipt.read_text())
                    self.assertEqual(recorded.get('commit'), commit)
                    self.assertIs(recorded.get('passed'), True)
                    self.assertEqual(recorded.get('job_id'), job['job_id'])
                else:
                    self.assertEqual(job.get('state'), 'failed')
                    self.assertRegex(job.get('error', ''), r'Instance tests failed')
                    self.assertNotEqual(job.get('tests'), 'passed')
                    self.assertFalse(receipt.exists(), 'Failed tests produced a receipt')


    def test_AT_API_0045_install_pinning(self):
        fixtures = json.loads(os.environ.get('BRIDGE_TEST_INSTALL_PROJECTS', '{}'))
        self.assertEqual(set(fixtures), {'receipt', 'auto_test', 'installer_failure', 'stale_commit', 'no_installer', 'test_failure'},
                         'Set BRIDGE_TEST_INSTALL_PROJECTS to six disposable installer fixtures')
        for scenario, fixture in fixtures.items():
            with self.subTest(scenario=scenario):
                project, _ = self.git_project('pull' if scenario == 'no_installer' else 'install', fixture.get('project'))
                commit = fixture.get('commit', '')
                self.assertRegex(commit, r'^[0-9a-f]{40}$')
                if scenario == 'no_installer':
                    self.rejected(*self.management('install', project=project, commit=commit), 422)
                    continue
                for invalid in (None, '', commit[:12], 'z' * 40):
                    self.rejected(*self.management('install', project=project, commit=invalid), 422)
                receipt = None
                if scenario in ('receipt', 'auto_test'):
                    state_dir = fixture.get('state_dir', '')
                    self.assertTrue(state_dir and Path(state_dir).is_absolute())
                    receipt = Path(state_dir) / ('tested-' + project + '-' + commit + '.json')
                    if scenario == 'receipt':
                        previous = json.loads(receipt.read_text())
                        self.assertEqual(previous.get('commit'), commit)
                        self.assertIs(previous.get('passed'), True)
                    else:
                        self.assertFalse(receipt.exists(), 'Automatic-test fixture must start without a receipt')
                status, submission = self.management('install', project=project, commit=commit)
                self.assertEqual(status, 200)
                job = self.wait_job(project, submission)
                self.assertEqual(job.get('action'), 'install')
                self.assertEqual(job.get('requested_commit'), commit)
                if scenario in ('receipt', 'auto_test'):
                    self.assertEqual(job.get('state'), 'succeeded')
                    self.assertEqual(job.get('commit'), commit)
                    self.assertEqual(job.get('installer_exit_code'), 0)
                    recorded = json.loads(receipt.read_text())
                    self.assertEqual(recorded.get('commit'), commit)
                    self.assertIs(recorded.get('passed'), True)
                    if scenario == 'receipt':
                        self.assertEqual(recorded, previous, 'Existing valid test receipt was replaced')
                    else:
                        self.assertEqual(recorded.get('job_id'), job['job_id'])
                else:
                    self.assertEqual(job.get('state'), 'failed')
                    self.assertIsInstance(job.get('error'), str)
                    if scenario == 'installer_failure':
                        self.assertRegex(job['error'], r'Installer failed')
                        self.assertIsInstance(job.get('installer_exit_code'), int)
                        self.assertNotEqual(job['installer_exit_code'], 0)
                    elif scenario == 'stale_commit':
                        self.assertRegex(job['error'], r'commit changed')
                        self.assertNotIn('installer_exit_code', job)
                    else:
                        self.assertRegex(job['error'], r'Instance tests failed')
                        self.assertNotIn('installer_exit_code', job)
                    self.assertNotEqual(job.get('health_check'), 'passed')


    def test_AT_API_0046_job_lifecycle(self):
        selected = os.environ.get('BRIDGE_TEST_JOB_PROJECT', '')
        self.assertTrue(selected.startswith('acceptance-fixture-'),
                        'Set BRIDGE_TEST_JOB_PROJECT to a clean disposable pull fixture')
        project, _ = self.git_project('pull', selected)
        for invalid in (None, '', 'not-a-job', 'a' * 31, 'g' * 32, '../job', [], 42):
            self.rejected(*self.management('status', project=project, job_id=invalid), 422)
        self.rejected(*self.management('status', project=project, job_id=uuid.uuid4().hex), 422)
        seen = set()
        for _ in range(2):
            status, submission = self.management('pull', project=project)
            self.assertEqual(status, 200)
            self.assertIs(submission.get('ok'), True)
            job_id = submission.get('job_id', '')
            self.assertRegex(job_id, r'^[0-9a-f]{32}$')
            self.assertNotIn(job_id, seen)
            seen.add(job_id)
            self.assertIn(submission.get('state'), ('queued', 'running'))
            rank = {'queued': 0, 'running': 1, 'succeeded': 2, 'failed': 2, 'interrupted': 2}
            previous = rank[submission['state']]
            deadline = time.monotonic() + 30
            terminal = None
            while time.monotonic() < deadline:
                status, result = self.management('status', project=project, job_id=job_id)
                self.assertEqual(status, 200)
                self.assertIs(result.get('ok'), True)
                job = result['job']
                self.assertEqual(job.get('job_id'), job_id)
                self.assertEqual(job.get('project'), project)
                self.assertEqual(job.get('action'), 'pull')
                self.assertIn(job.get('state'), rank)
                self.assertGreaterEqual(rank[job['state']], previous, 'Job state moved backwards')
                previous = rank[job['state']]
                if previous == 2:
                    terminal = job
                    break
                time.sleep(0.1)
            self.assertIsNotNone(terminal, 'Job did not reach a terminal state')
            self.assertEqual(terminal['state'], 'succeeded', 'Clean disposable pull must succeed')
            self.assertRegex(terminal.get('commit', ''), r'^[0-9a-f]{40}$')
            status, repeated = self.management('status', project=project, job_id=job_id)
            self.assertEqual(status, 200)
            self.assertIs(repeated.get('ok'), True)
            for key in ('job_id', 'project', 'action', 'state', 'commit'):
                self.assertEqual(repeated['job'].get(key), terminal.get(key), 'Terminal job changed')


    def test_AT_API_0047_isolation(self):
        fixture = json.loads(os.environ.get('BRIDGE_TEST_ISOLATION', '{}'))
        project, other = fixture.get('project', ''), fixture.get('other_project', '')
        self.assertNotEqual(project, other)
        self.assertTrue(all(p.startswith('acceptance-fixture-') for p in (project, other)))
        self.assertEqual(os.environ.get('BRIDGE_TEST_ALLOW_FIXTURES'), '1')
        peer_config = fixture.get('peer', {})
        peer_url = peer_config.get('url', '')
        parsed = urllib.parse.urlsplit(peer_url)
        self.assertIn(parsed.scheme, ('http', 'https'))
        self.assertTrue(parsed.netloc)
        self.assertFalse(parsed.username or parsed.password or parsed.query or parsed.fragment)
        self.assertNotEqual(peer_url.rstrip('/'), self.url.rstrip('/'))
        peer = Acceptance('test_AT_API_0047_isolation')
        peer.url, peer.timeout = peer_url, self.timeout
        peer.token_env = peer_config.get('token_env', 'BRIDGE_TEST_PEER_TOKEN')
        endpoints = [(self, fixture), (peer, peer_config)]
        jobs = []
        for endpoint, config in endpoints:
            status, discovery = endpoint.request()
            self.assertEqual(status, 200)
            self.assertEqual(discovery.get('environment'), config.get('environment'))
            status, registered = endpoint.management('projects')
            self.assertEqual(status, 200)
            entries = {p['project']: p for p in registered['projects']}
            for name in (project, other):
                self.assertIn(name, entries)
                self.assertIn('pull', entries[name]['actions'])
                status, submission = endpoint.management('pull', project=name)
                self.assertEqual(status, 200)
                job = endpoint.wait_job(name, submission)
                self.assertEqual(job.get('state'), 'succeeded')
                jobs.append((endpoint, name, job['job_id']))
                wrong = other if name == project else project
                endpoint.rejected(*endpoint.management('status', project=wrong, job_id=job['job_id']), 422)
                if 'read' in entries[name]['actions']:
                    status, result = endpoint.management('read', project=name, path='isolation-marker.txt')
                    self.assertEqual(status, 200)
                    self.assertEqual(base64.b64decode(result['content'], validate=True).decode('utf-8'), config['markers'][name])
                else:
                    endpoint.rejected(*endpoint.management('read', project=name, path='isolation-marker.txt'), 400)
            endpoint.rejected(*endpoint.management('status', project=project,
                environment='acceptance-wrong-environment', job_id=job['job_id']), 422)
        self.assertEqual(len({job_id for _, _, job_id in jobs}), 4)
        for origin, name, job_id in jobs:
            target = peer if origin is self else self
            target.rejected(*target.management('status', project=name, job_id=job_id), 422)
            status, result = origin.management('status', project=name, job_id=job_id)
            self.assertEqual(status, 200)
            self.assertEqual(result['job']['project'], name)
            self.assertEqual(result['job']['state'], 'succeeded')


    def test_AT_API_0048_recovery_and_concurrency(self):
        status, discovery = self.request()
        self.assertEqual(status, 200)
        self.assertIs(discovery.get('ok'), True)
        source = Path(__file__).resolve().parents[1] / 'services' / 'deploy_manager.py'
        self.assertTrue(source.is_file(), 'Run isolated worker fixture from the complete repository checkout')
        spec = importlib.util.spec_from_file_location('bridge_acceptance_worker', source)
        worker = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(worker)
        entered, release = threading.Event(), threading.Event()
        head = 'a' * 40
        class FixtureManager(worker.Manager):
            def validate_at(self, repo, clean=True): pass
            def git(self, *args): return head if args == ('rev-parse', 'HEAD') else ''
            def execute_installer(self, job, repo):
                entered.set()
                if not release.wait(5): raise RuntimeError('Fixture release timed out')
                raise RuntimeError('Fixture installer interrupted')
        with tempfile.TemporaryDirectory(prefix='bridge-acceptance-recovery-') as temporary:
            root = Path(temporary)
            repo = root / 'acceptance-fixture-worker'
            repo.mkdir()
            config = {'repository': str(repo), 'environment': 'dev', 'project': repo.name,
                      'permissions': ['install', 'pull', 'status'], 'test_commands': [],
                      'installer': 'fixture-installer.sh'}
            state = root / 'state'
            first = FixtureManager(config, state)
            second = FixtureManager(config, state)
            def terminal(manager, job_id):
                deadline = time.monotonic() + 5
                while time.monotonic() < deadline:
                    job = manager.request({'action': 'status', 'job_id': job_id})['job']
                    if job['state'] in ('succeeded', 'failed', 'interrupted'): return job
                    time.sleep(0.01)
                self.fail('Isolated worker fixture did not finish')
            submitted = first.request({'action': 'install', 'commit': head})
            try:
                self.assertTrue(entered.wait(5), 'Fixture installer did not start')
                with self.assertRaisesRegex(ValueError, 'Another deployment job'):
                    first.request({'action': 'pull'})
                competing = second.request({'action': 'pull'})
                rejected = terminal(second, competing['job_id'])
                self.assertEqual(rejected['state'], 'failed')
                self.assertTrue(rejected.get('error'))
                self.assertNotIn('commit', rejected)
            finally:
                release.set()
            interrupted = terminal(first, submitted['job_id'])
            self.assertEqual(interrupted['state'], 'failed')
            self.assertIn('Fixture installer interrupted', interrupted.get('error', ''))
            self.assertNotEqual(interrupted.get('health_check'), 'passed')
            self.assertIsNone(first.active)
            for record in state.glob('*.json'):
                self.assertIsInstance(json.loads(record.read_text()), dict)
            seeded = []
            for value in ('queued', 'running', 'succeeded'):
                job_id = uuid.uuid4().hex
                first.save({'job_id': job_id, 'project': repo.name, 'action': 'install', 'state': value})
                seeded.append((job_id, value))
            restarted = worker.Manager(config, state)
            for job_id, original in seeded:
                job = restarted.request({'action': 'status', 'job_id': job_id})['job']
                self.assertEqual(job['state'], 'succeeded' if original == 'succeeded' else 'interrupted')
                if original != 'succeeded':
                    self.assertIn('restarted', job.get('error', ''))
                    self.assertNotEqual(job.get('health_check'), 'passed')
            self.assertEqual(len(list(state.glob('*.json'))), 5)
            self.assertFalse(list(state.glob('*.tmp')), 'Incomplete job publication remained')


    def test_AT_API_0049_backend_failures(self):
        status, discovery = self.request()
        self.assertEqual(status, 200)
        self.assertIs(discovery.get('ok'), True)
        fixtures = json.loads(os.environ.get('BRIDGE_TEST_FAILURE_ENDPOINTS', '{}'))
        expected = {'missing_config': (503, None), 'invalid_config': (503, None),
                    'missing_token': (503, 'echo'), 'missing_management_token': (401, 'projects'),
                    'diagnostic_unavailable': (503, 'status'), 'management_unavailable': (503, 'projects'),
                    'diagnostic_timeout': (502, 'status'), 'management_timeout': (502, 'projects'),
                    'malformed_diagnostic': (502, 'status'), 'malformed_management': (502, 'projects')}
        self.assertEqual(set(fixtures), set(expected),
                         'Set BRIDGE_TEST_FAILURE_ENDPOINTS to ten preconfigured isolated failure endpoints')
        self.assertEqual(os.environ.get('BRIDGE_TEST_ALLOW_FIXTURES'), '1')
        for scenario, (code, operation) in expected.items():
            with self.subTest(scenario=scenario):
                config = fixtures[scenario]
                url = config.get('url', '')
                parsed = urllib.parse.urlsplit(url)
                self.assertIn(parsed.scheme, ('http', 'https'))
                self.assertTrue(parsed.netloc)
                self.assertFalse(parsed.username or parsed.password or parsed.query or parsed.fragment)
                self.assertNotEqual(url.rstrip('/'), self.url.rstrip('/'), 'Use isolated broken fixtures')
                endpoint = Acceptance('test_AT_API_0049_backend_failures')
                endpoint.url, endpoint.timeout = url, max(self.timeout, 20)
                endpoint.token_env = config.get('token_env', self.token_env)
                if operation == 'projects':
                    response = endpoint.management('projects')
                elif operation == 'echo':
                    response = endpoint.request(method='POST', headers=endpoint.authenticated_headers(),
                        body={'operation': 'echo', 'message': 'acceptance failure probe'})
                else:
                    response = endpoint.request(query={'test': operation} if operation else None)
                endpoint.rejected(*response, code)
                self.assertNotIn('job_id', response[1], 'Backend failure unexpectedly submitted a job')


    def test_AT_API_0050_safe_workflow(self):
        status, discovery = self.request()
        self.assertEqual(status, 200)
        self.assertIs(discovery.get('ok'), True)
        self.assertEqual(os.environ.get('BRIDGE_TEST_ALLOW_FIXTURES'), '1')
        fixture = json.loads(os.environ.get('BRIDGE_TEST_WORKFLOW', '{}'))
        project = fixture.get('project', '')
        self.assertTrue(project.startswith('acceptance-fixture-'))
        canary = fixture.get('secret_canary', '')
        self.assertGreaterEqual(len(canary), 12, 'Seed a unique secret canary in the isolated fixtures')
        clients = []
        secrets = [canary]
        for role in ('dev', 'deployment'):
            config = fixture.get(role, {})
            url = config.get('url', '')
            parsed = urllib.parse.urlsplit(url)
            self.assertIn(parsed.scheme, ('http', 'https'))
            self.assertTrue(parsed.netloc)
            self.assertFalse(parsed.username or parsed.password or parsed.query or parsed.fragment)
            token_env = config.get('token_env', '')
            self.assertTrue(token_env and os.environ.get(token_env), 'Supply workflow tokens at runtime')
            secrets.append(os.environ[token_env])
            client = Acceptance('test_AT_API_0050_safe_workflow')
            client.url, client.timeout, client.token_env = url, self.timeout, token_env
            clients.append(client)
        dev, deployment = clients
        self.assertNotEqual(dev.url.rstrip('/'), deployment.url.rstrip('/'))
        def audit(client):
            def observed(**kwargs):
                status, result = Acceptance.request(client, **kwargs)
                rendered = result if isinstance(result, str) else json.dumps(result, ensure_ascii=False)
                rendered += json.dumps(dict(client.last_headers))
                for secret in secrets:
                    self.assertNotIn(secret, rendered, 'Response exposed a credential or secret canary')
                return status, result
            client.request = observed
        for client in clients:
            audit(client)
            client.test_AT_API_0012_html_view()
            status, projects = client.management('projects')
            self.assertEqual(status, 200)
            self.assertIn(project, [p['project'] for p in projects['projects']])
        dev.rejected(*dev.management('read', project=project, path='.env'), 422)
        content = ('Workflow acceptance ' + uuid.uuid4().hex + '\n').encode()
        status, before = dev.management('read', project=project, path='workflow.txt')
        self.assertEqual(status, 200)
        status, written = dev.management('write', project=project, path='workflow.txt',
            expected_sha256=before['sha256'], encoding='base64', content=base64.b64encode(content).decode())
        self.assertEqual(status, 200)
        self.assertEqual(written.get('sha256'), hashlib.sha256(content).hexdigest())
        status, readback = dev.management('read', project=project, path='workflow.txt')
        self.assertEqual(status, 200)
        self.assertEqual(base64.b64decode(readback['content'], validate=True), content)
        status, review = dev.management('diff', project=project, paths=['workflow.txt'])
        self.assertEqual(status, 200)
        status, submitted = dev.management('commit', project=project, paths=['workflow.txt'],
            expected_head=review['head'], expected_snapshot=review['snapshot'], message='Disposable workflow acceptance',
            author={'name': 'Bridge Acceptance', 'email': 'acceptance@example.invalid'})
        self.assertEqual(status, 200)
        committed = dev.wait_job(project, submitted)
        self.assertEqual(committed.get('state'), 'succeeded')
        commit = committed.get('commit', '')
        self.assertRegex(commit, r'^[0-9a-f]{40}$')
        self.assertNotEqual(commit, review['head'])
        status, submitted = dev.management('push', project=project, expected_head=commit)
        self.assertEqual(status, 200)
        pushed = dev.wait_job(project, submitted)
        self.assertEqual(pushed.get('state'), 'succeeded')
        self.assertEqual(pushed.get('commit'), commit)
        remote, branch = fixture.get('remote', ''), fixture.get('branch', '')
        self.assertTrue(remote and not remote.startswith('-'))
        parsed = urllib.parse.urlsplit(remote)
        self.assertIn(parsed.scheme, ('', 'file', 'ssh', 'https'))
        self.assertFalse(parsed.password or (parsed.scheme == 'https' and parsed.username))
        self.assertRegex(branch, r'^[A-Za-z0-9][A-Za-z0-9._/-]*$')
        observed = subprocess.run(['git', 'ls-remote', '--heads', remote, 'refs/heads/' + branch],
            capture_output=True, text=True, timeout=30,
            env={**os.environ, 'GIT_TERMINAL_PROMPT': '0', 'GIT_ALLOW_PROTOCOL': 'file:ssh:https'})
        self.assertEqual(observed.returncode, 0)
        self.assertIn([commit, 'refs/heads/' + branch], [line.split() for line in observed.stdout.splitlines()])
        status, submitted = deployment.management('pull', project=project)
        self.assertEqual(status, 200)
        pulled = deployment.wait_job(project, submitted)
        self.assertEqual(pulled.get('state'), 'succeeded')
        self.assertEqual(pulled.get('commit'), commit)
        status, submitted = deployment.management('install', project=project, commit=commit)
        self.assertEqual(status, 200)
        installed = deployment.wait_job(project, submitted)
        self.assertEqual(installed.get('state'), 'succeeded')
        self.assertEqual(installed.get('commit'), commit)
        self.assertEqual(installed.get('installer_exit_code'), 0)
        checkout = Path(fixture.get('deployment_checkout', ''))
        self.assertTrue(checkout.is_absolute() and checkout.name == project)
        self.assertEqual((checkout / 'workflow.txt').read_bytes(), content,
                         'Deployment checkout differs from the edited source')


@secure_output
def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--url', default=os.environ.get('BRIDGE_BASE_URL'))
    parser.add_argument('--timeout', type=float, default=10)
    parser.add_argument('--case', help='Stable ID, e.g. AT-API-0001')
    parser.add_argument('--environment', help='Environment label; defaults to local instance configuration')
    parser.add_argument('--deployed-commit', help='Verified full commit hash actually deployed; omitted means unknown')
    parser.add_argument('--results-dir', default=str(Path.home() / '.local' / 'state' / 'blacksheep-bridge' / 'acceptance-results'))
    parser.add_argument('--keep-details', type=int, default=20)
    parser.add_argument('--token-env', default='BRIDGE_TEST_TOKEN', help='Environment variable holding the token for authenticated cases')
    args = parser.parse_args()
    if not args.environment or not args.url:
        try:
            config = json.loads(Acceptance.instance_config.read_text(encoding='utf-8'))
            if not isinstance(config, dict):
                raise ValueError('Invalid instance configuration')
        except (OSError, ValueError):
            parser.error('Cannot load local instance configuration; supply explicit environment and URL')
        local_environment = config.get('environment')
        local_url = config.get('api_url')
        if args.environment and args.environment != local_environment:
            parser.error('Explicit environment differs from local configuration; supply explicit URL')
        if args.url and args.url != local_url:
            parser.error('Explicit URL differs from local configuration; supply explicit environment')
        args.environment = args.environment or local_environment
        args.url = args.url or local_url
    if not isinstance(args.environment, str) or not args.environment.strip():
        parser.error('Local instance configuration lacks an environment label')
    if not isinstance(args.url, str):
        parser.error('Local instance configuration lacks an API URL')
    parsed = urllib.parse.urlsplit(args.url or '')
    if parsed.scheme not in ('http', 'https') or not parsed.netloc or parsed.query or parsed.fragment or parsed.username or parsed.password:
        parser.error('Supply --url or BRIDGE_BASE_URL: exact HTTP(S) endpoint, without credentials, query or fragment')
    if args.timeout <= 0:
        parser.error('--timeout must be positive')
    if args.keep_details < 1:
        parser.error('--keep-details must be positive')
    if args.deployed_commit and (len(args.deployed_commit) != 40 or any(c not in '0123456789abcdefABCDEF' for c in args.deployed_commit)):
        parser.error('--deployed-commit must be a full 40-character hexadecimal hash')
    Acceptance.url, Acceptance.timeout = args.url, args.timeout
    Acceptance.token_env = args.token_env
    names = unittest.defaultTestLoader.getTestCaseNames(Acceptance)
    if args.case:
        names = [name for name in names if name.startswith('test_' + args.case.replace('-', '_') + '_')]
        if not names:
            parser.error('Unknown case ID')
    suite = unittest.TestSuite(Acceptance(name) for name in names)
    result = unittest.TextTestRunner(verbosity=2, resultclass=RecordedResult).run(suite)
    report = save_report(args.results_dir, args.environment, args.url, args.deployed_commit, result, args.keep_details)
    print('Saved run summary:', report)
    return 0 if result.wasSuccessful() else 1

if __name__ == '__main__':
    sys.exit(main())
