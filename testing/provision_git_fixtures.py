#!/usr/bin/env python3
"""Stage fresh, disposable DEV Git fixtures for AT-API-37/38/39/41/42/43/46.

Default: describe the plan only. --self-test: exercise Git operations in a
temporary sandbox. --apply: create exclusively new paths under the verified DEV
root and write a mode-0600 registry fragment and EnvironmentFile for operator
review. Never changes the instance registry, starts a persistent service, or
restarts a worker. Regenerate fresh fixtures for each complete run.
"""
from __future__ import annotations

import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import tempfile
import threading
from urllib.parse import urlsplit
import uuid

DEV = Path('/srv/dev')
CONFIG = DEV / 'blacksheep-bridge/var/config/instance.json'
BRANCH = 'main'
PREFIX = 'acceptance-fixture-'
SCENARIOS = ('git', 'non-fast-forward', 'auth-failure', 'pull-clean',
             'pull-dirty', 'pull-diverged', 'pull-fetch-failure')
AUTH_PORT = 18797


def check_dev():
    """Fail closed on symlinked paths, wrong ownership, or non-DEV config."""
    if os.geteuid() != 0:
        raise ValueError('Apply requires the authorized local root operator')
    for p in (DEV, *reversed(CONFIG.parents)):
        if p == Path('/'):
            continue
        if p.is_symlink() or not p.is_dir():
            raise ValueError('DEV configuration parent is missing or redirected')
    if DEV.stat().st_uid != 0 or DEV.stat().st_mode & 0o022:
        raise ValueError('Expected protected root-owned DEV root')
    st = CONFIG.lstat()
    if not stat.S_ISREG(st.st_mode) or st.st_uid != 0 or st.st_mode & 0o022:
        raise ValueError('Expected protected root-owned DEV instance configuration')
    data = json.loads(CONFIG.read_text(encoding='utf-8'))
    app = DEV / 'blacksheep-bridge'
    if (data.get('schema_version') != 4 or
            data.get('environment') != 'dev' or data.get('profile') != 'authoring' or
            data.get('application_root') != str(app) or
            data.get('project_root') != str(DEV) or
            not isinstance(data.get('projects'), dict) or
            data['projects'].get('blacksheep-bridge', {}).get('repository') != str(app)):
        raise ValueError('Refusing to apply outside this DEV authoring instance')
    needed = {'git_status', 'diff', 'commit', 'push', 'pull', 'status'}
    if not needed <= set(data.get('permissions', [])):
        raise ValueError('DEV instance lacks required fixture actions')
    return data['projects']


def run_git(path, *args, check=True):
    # No inherited Git config, helpers, hooks, prompts, or network protocols other
    # than local file transport and the fixture's loopback HTTP endpoint.
    env = {'PATH': '/usr/bin:/bin', 'LANG': 'C', 'LC_ALL': 'C',
           'HOME': '/nonexistent', 'GIT_CONFIG_NOSYSTEM': '1',
           'GIT_CONFIG_GLOBAL': '/dev/null', 'GIT_TERMINAL_PROMPT': '0',
           'GIT_ALLOW_PROTOCOL': 'file:http', 'GIT_AUTHOR_NAME': 'Bridge Fixture',
           'GIT_AUTHOR_EMAIL': 'fixture@example.invalid',
           'GIT_COMMITTER_NAME': 'Bridge Fixture',
           'GIT_COMMITTER_EMAIL': 'fixture@example.invalid'}
    cmd = ['git', '-c', 'core.hooksPath=/dev/null', '-c', 'core.fsmonitor=false',
           '-c', 'commit.gpgsign=false', '-c', 'credential.helper=', '-C',
           str(path), *args]
    proc = subprocess.run(cmd, env=env, stdin=subprocess.DEVNULL,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          text=True, timeout=30)
    if check and proc.returncode:
        # Fixed commands and synthetic fixture data only; never dump environment.
        # These are fixed synthetic local operations. Only initialization
        # diagnostics are safe to expose; other errors may include URLs.
        detail = proc.stderr.strip().splitlines()[-1][:240] if args[0] == 'init' and proc.stderr.strip() else ''
        raise RuntimeError('Fixture Git operation failed: ' + args[0] + (': ' + detail if detail else ''))
    return proc


def git(path, *args):
    return run_git(path, *args).stdout.rstrip('\n')


def new_dir(path):
    path.mkdir(mode=0o700, exist_ok=False)
    return path


def write_exclusive(path, content):
    with os.fdopen(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600),
                   'w', encoding='utf-8') as f:
        f.write(content)


def put(repo, name, content):
    (repo / name).write_text(content, encoding='utf-8')


def commit(repo, message):
    git(repo, 'add', '--all')
    git(repo, 'commit', '-m', message)
    return git(repo, 'rev-parse', 'HEAD')


def seed(root, storage, name):
    """Make a unique checkout with a real independent local bare remote."""
    repo = new_dir(root / name)
    remote = new_dir(storage / (name + '.git'))
    # Use symbolic-ref instead of --initial-branch (unsupported on Git < 2.28).
    git(remote, 'init', '--bare')
    git(remote, 'symbolic-ref', 'HEAD', 'refs/heads/' + BRANCH)
    git(repo, 'init')
    git(repo, 'symbolic-ref', 'HEAD', 'refs/heads/' + BRANCH)
    for file in ('canary.txt', 'staged.txt', 'unstaged.txt'):
        put(repo, file, 'fixture baseline\n')
    commit(repo, 'Fixture baseline')
    git(repo, 'remote', 'add', 'origin', str(remote))
    # Reset inherited credential helpers for this fixture checkout only.
    git(repo, 'config', '--local', 'credential.helper', '')
    git(repo, 'push', 'origin', 'HEAD:refs/heads/' + BRANCH)
    return repo, remote


def advance_remote(storage, remote, name):
    actor = new_dir(storage / (name + '-upstream'))
    git(actor, 'clone', '--branch', BRANCH, str(remote), '.')
    put(actor, 'canary.txt', 'remote advance\n')
    head = commit(actor, 'Remote fixture change')
    git(actor, 'push', 'origin', 'HEAD:refs/heads/' + BRANCH)
    return head


def create_fixtures(root, existing, run_id, auth_port):
    if not re.fullmatch(r'[0-9a-f]{12}', run_id):
        raise ValueError('Invalid generated fixture run ID')
    names = {s: PREFIX + s + '-' + run_id for s in SCENARIOS}
    storage = root / (PREFIX + 'storage-' + run_id)
    targets = [storage, *(root / n for n in names.values())]
    if any(n in existing for n in names.values()) or any(os.path.lexists(p) for p in targets):
        raise ValueError('Fixture target or registered name already exists')
    new_dir(storage)
    projects, remotes, checkouts, expected = {}, {}, {}, {}
    for scenario, name in names.items():
        repo, remote = seed(root, storage, name)
        checkouts[scenario], remotes[scenario] = repo, remote
        projects[name] = {'repository': str(repo), 'origin': str(remote),
                          'branch': BRANCH, 'installer': None, 'test_commands': []}

    repo = checkouts['git']
    put(repo, 'staged.txt', 'fixture staged change\n')
    git(repo, 'add', '--', 'staged.txt')
    put(repo, 'unstaged.txt', 'fixture unstaged change\n')
    put(repo, 'untracked.txt', 'fixture untracked data\n')

    for scenario in ('non-fast-forward', 'pull-clean', 'pull-dirty', 'pull-diverged'):
        expected[scenario] = advance_remote(storage, remotes[scenario], names[scenario])
    for scenario in ('non-fast-forward', 'pull-diverged', 'auth-failure'):
        put(checkouts[scenario], 'canary.txt', 'local fixture change\n')
        commit(checkouts[scenario], 'Local fixture change')
    put(checkouts['pull-dirty'], 'canary.txt', 'dirty local fixture\n')

    # A real fetch failure: the originally configured fixture-only bare path
    # becomes unavailable. No external URL or real repository is contacted.
    unavailable = remotes['pull-fetch-failure']
    offline = storage / (unavailable.name + '.offline')
    if os.path.lexists(offline):
        raise ValueError('Unexpected fixture target')
    unavailable.rename(offline)

    # Real Git read-only HTTP repository: smart upload-pack is served by
    # git-http-backend; receive-pack requires HTTP authentication (401).
    auth_remote = remotes['auth-failure']
    auth_url = f'http://127.0.0.1:{auth_port}/{auth_remote.name}'
    git(checkouts['auth-failure'], 'remote', 'set-url', 'origin', auth_url)
    projects[names['auth-failure']]['origin'] = auth_url
    env = {
        'BRIDGE_TEST_ALLOW_FIXTURES': '1',
        'BRIDGE_TEST_GIT_PROJECT': names['git'],
        'BRIDGE_TEST_GIT_REMOTE': str(remotes['git']),
        'BRIDGE_TEST_PUSH_FAILURE_PROJECTS': json.dumps({
            'non_fast_forward': {'project': names['non-fast-forward'],
                                 'remote': str(remotes['non-fast-forward'])},
            'authentication_failure': {'project': names['auth-failure'],
                                       # Observe the very same bare repository over the allowed local
                                       # file protocol; only the configured push origin uses HTTP.
                                       'remote': str(auth_remote)}}, separators=(',', ':')),
        'BRIDGE_TEST_PULL_PROJECTS': json.dumps({
            suffix: {'project': names[scenario], 'checkout': str(checkouts[scenario]),
                     **({'expected_commit': expected[scenario]} if suffix == 'clean' else {})}
            for suffix, scenario in (('clean', 'pull-clean'), ('dirty', 'pull-dirty'),
                ('diverged', 'pull-diverged'), ('fetch_failure', 'pull-fetch-failure'))},
            separators=(',', ':')),
        'BRIDGE_TEST_JOB_PROJECT': names['pull-clean'],
    }
    write_exclusive(storage / 'registry-fragment.json',
                    json.dumps({'projects': projects}, indent=2) + '\n')
    # All values are generated paths/names and JSON. Single-quote delimiters
    # preserve JSON double quotes under systemd EnvironmentFile parsing.
    if any("'" in value or '\n' in value for value in env.values()):
        raise ValueError('Invalid generated EnvironmentFile value')
    write_exclusive(storage / 'fixture.env', ''.join(f"{key}='{value}'\n" for key, value in env.items()))
    return storage, names, checkouts, remotes, expected, auth_remote


def auth_handler(remote):
    """Serve exactly one disposable repository on a loopback-only listener."""
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):
            pass  # do not log credentials or request data

        def do_GET(self):
            self.serve_git()

        def do_POST(self):
            self.serve_git()

        def serve_git(self):
            parsed = urlsplit(self.path)
            base = '/' + remote.name
            if ((parsed.path == base + '/info/refs' and
                    parsed.query == 'service=git-receive-pack') or
                    (parsed.path == base + '/git-receive-pack' and not parsed.query)):
                self.send_response(401)
                self.send_header('WWW-Authenticate', 'Basic realm="Disposable fixture read-only repository"')
                self.send_header('Content-Length', '0')
                self.end_headers()
                return
            valid_read = ((self.command == 'GET' and parsed.path == base + '/info/refs' and
                           parsed.query == 'service=git-upload-pack') or
                          (self.command == 'POST' and parsed.path == base + '/git-upload-pack' and not parsed.query))
            if not valid_read:
                self.send_error(404)
                return
            try:
                length = int(self.headers.get('Content-Length', '0'))
                if length < 0 or length > 1024 * 1024:
                    self.send_error(413)
                    return
                body = self.rfile.read(length)
                env = {'PATH': '/usr/bin:/bin', 'HOME': '/nonexistent',
                       'LANG': 'C', 'GIT_CONFIG_NOSYSTEM': '1',
                       'GIT_CONFIG_GLOBAL': '/dev/null', 'GIT_PROJECT_ROOT': str(remote.parent),
                       'GIT_HTTP_EXPORT_ALL': '1', 'PATH_INFO': parsed.path,
                       'QUERY_STRING': parsed.query, 'REQUEST_METHOD': self.command,
                       'CONTENT_LENGTH': str(length),
                       'CONTENT_TYPE': self.headers.get('Content-Type', ''),
                       'REMOTE_ADDR': '127.0.0.1', 'SERVER_PROTOCOL': 'HTTP/1.1'}
                proc = subprocess.run(['git', 'http-backend'], input=body,
                    capture_output=True, env=env, timeout=30)
                head, sep, payload = proc.stdout.partition(b'\r\n\r\n')
                if proc.returncode or not sep:
                    self.send_error(502)
                    return
                headers = [line.split(b': ', 1) for line in head.split(b'\r\n')]
                status = next((int(v.split()[0]) for k, v in headers if k.lower() == b'status'), 200)
                self.send_response(status)
                for key, val in headers:
                    if key.lower() not in (b'status', b'content-length'):
                        self.send_header(key.decode('ascii'), val.decode('latin1'))
                self.send_header('Content-Length', str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)
            except (OSError, ValueError, subprocess.TimeoutExpired):
                self.send_error(502)
    return Handler


def valid_auth_remote(remote):
    remote = Path(remote)
    if (not remote.is_absolute() or remote.is_symlink() or
            remote.parent.parent != DEV or
            not re.fullmatch(PREFIX + r'storage-[0-9a-f]{12}', remote.parent.name) or
            not re.fullmatch(PREFIX + r'auth-failure-[0-9a-f]{12}\.git', remote.name) or
            remote.parent.is_symlink() or not remote.is_dir() or
            remote.parent.name[-12:] != remote.name[-16:-4]):
        raise ValueError('Refusing to serve a non-disposable DEV repository')
    if any(p.stat().st_uid != 0 or p.stat().st_mode & 0o022 for p in (remote.parent, remote)):
        raise ValueError('Expected protected root-owned fixture paths')
    if git(remote, 'rev-parse', '--is-bare-repository') != 'true':
        raise ValueError('Expected bare Git fixture')
    return remote


def self_test():
    with tempfile.TemporaryDirectory(prefix='bridge-fixture-selftest-') as tmp:
        root = Path(tmp).resolve()
        run_id = uuid.uuid4().hex[:12]
        # Reserve a port briefly while setting up, then bind the read-only server.
        from socket import socket
        with socket() as probe:
            probe.bind(('127.0.0.1', 0))
            port = probe.getsockname()[1]
        storage, names, repos, remotes, expected, auth = create_fixtures(root, {}, run_id, port)
        with ThreadingHTTPServer(('127.0.0.1', port), auth_handler(auth)) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                main = repos['git']
                # Exact initial state required by AT37 and AT38.
                status = git(main, 'status', '--porcelain')
                assert status.splitlines() == ['M  staged.txt', ' M unstaged.txt', '?? untracked.txt']
                tip = commit(main, 'Scoped fixture change')
                git(main, 'push', 'origin', 'HEAD:refs/heads/' + BRANCH)
                assert git(main, 'ls-remote', '--heads', str(remotes['git']), 'refs/heads/' + BRANCH).startswith(tip+'\t')
                failed = run_git(repos['non-fast-forward'], 'push', 'origin', 'HEAD:refs/heads/' + BRANCH, check=False)
                assert failed.returncode and re.search(r'non.fast.forward|fetch first|rejected', failed.stderr, re.I)
                observed = git(repos['auth-failure'], 'ls-remote', '--heads', str(auth), 'refs/heads/' + BRANCH)
                assert git(repos['auth-failure'], 'ls-remote', '--heads', 'origin', 'refs/heads/' + BRANCH) == observed
                assert observed
                denied = run_git(repos['auth-failure'], 'push', 'origin', 'HEAD:refs/heads/' + BRANCH, check=False)
                assert denied.returncode and re.search(r'permission denied|authentication|could not read|access denied', denied.stderr, re.I)
                assert git(repos['auth-failure'], 'ls-remote', '--heads', str(auth), 'refs/heads/' + BRANCH) == observed
                clean = repos['pull-clean']
                git(clean, 'fetch', '--no-tags', 'origin', BRANCH)
                git(clean, 'merge', '--ff-only', 'FETCH_HEAD')
                assert git(clean, 'rev-parse', 'HEAD') == expected['pull-clean']
                for scenario in ('pull-dirty', 'pull-diverged', 'pull-fetch-failure'):
                    repo = repos[scenario]
                    before = (git(repo, 'rev-parse', 'HEAD'), git(repo, 'status', '--porcelain'))
                    if scenario == 'pull-dirty':
                        assert before[1]  # manager rejects dirty before fetching
                    else:
                        fetch = run_git(repo, 'fetch', '--no-tags', 'origin', BRANCH, check=False)
                        if scenario == 'pull-fetch-failure':
                            assert fetch.returncode
                        else:
                            assert not fetch.returncode
                            assert run_git(repo, 'merge', '--ff-only', 'FETCH_HEAD', check=False).returncode
                    assert (git(repo, 'rev-parse', 'HEAD'), git(repo, 'status', '--porcelain')) == before
                assert stat.S_IMODE((storage/'fixture.env').stat().st_mode) == 0o600
                assert len(json.loads((storage/'registry-fragment.json').read_text())['projects']) == 7
                try:
                    create_fixtures(root, {}, run_id, port)
                except ValueError:
                    pass
                else:
                    raise AssertionError('Refused to overwrite existing fixtures')
            finally:
                server.shutdown()
                thread.join(timeout=3)
    print('PASS: seven fixture Git states, real push authentication denial, mode-0600 plan, collision refusal. No DEV data touched.')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--apply', action='store_true', help='Create new fixtures on verified DEV only')
    mode.add_argument('--self-test', action='store_true', help='Exercise temporary local fixtures')
    mode.add_argument('--serve-auth', type=Path, help='Run the fixture-only loopback read-only Git server')
    parser.add_argument('--auth-port', type=int, default=AUTH_PORT)
    args = parser.parse_args()
    if not 1024 <= args.auth_port <= 65535:
        parser.error('Auth port must be nonprivileged')
    if args.self_test:
        self_test()
    elif args.serve_auth is not None:
        check_dev()
        remote = valid_auth_remote(args.serve_auth)
        with ThreadingHTTPServer(('127.0.0.1', args.auth_port), auth_handler(remote)) as server:
            print('Fixture-only read-only Git endpoint ready on loopback', flush=True)
            server.serve_forever()
    elif args.apply:
        existing = check_dev()
        os.umask(0o077)
        # Refuse a port already occupied before creating any fixture state.
        from socket import socket
        with socket() as probe:
            probe.bind(('127.0.0.1', args.auth_port))
        storage, _, _, _, _, auth = create_fixtures(DEV, existing, uuid.uuid4().hex[:12], args.auth_port)
        print('Created seven exclusively new disposable DEV repositories.')
        print('Review and register the registry fragment:', storage / 'registry-fragment.json')
        print('Review and configure the protected EnvironmentFile:', storage / 'fixture.env')
        print('Start fixture-only loopback read-only Git service using this script:')
        print(f'  --serve-auth {auth} --auth-port {args.auth_port}')
        print('Registry and workers unchanged. Operator must register, configure, launch listener, and restart DEV before acceptance.')
    else:
        print('DRY RUN — no writes or network calls.')
        print('Would create 7 exclusively new disposable DEV Git checkouts and bare fixture remotes.')
        print('Would write a protected registry fragment and EnvironmentFile; operator review/activation required.')
        print('AT37/38/39/41/42/43/46 targeted. Test/installer and multi-endpoint fixtures remain separate.')
        print('Use --self-test for a temporary local test; authorized root operator uses --apply on DEV.')


if __name__ == '__main__':
    main()
