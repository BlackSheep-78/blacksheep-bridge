#!/usr/bin/env python3
"""Stage three fresh disposable DEV repositories for AT-API-0044 only.

Default: plan (no writes). --self-test: real Git and unittest in a temporary
directory. --apply: authorized root operator creates independent checkouts and
bare remotes on a verified DEV instance and protected metadata for review.
Does not modify the active registry, load service environment, restart workers,
create test receipts, or access LIVE. Re-seed fresh fixtures for each run.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import tempfile
import uuid

DEV = Path('/srv/dev')
APP = DEV / 'blacksheep-bridge'
CONFIG = APP / 'var/config/instance.json'
STATE = APP / 'var/jobs'
PREFIX = 'acceptance-fixture-test-'
BRANCH = 'main'
SCENARIOS = ('passing', 'failing', 'unsupported')
ENV_KEY = 'BRIDGE_TEST_TEST_PROJECTS'
TEST_PATH = 'tests/unit/test_fixture.py'
TEST_MODULE = 'tests.unit.test_fixture'
GIT_ENV = {
    'PATH': '/usr/bin:/bin', 'LANG': 'C', 'LC_ALL': 'C',
    'HOME': '/nonexistent', 'GIT_CONFIG_NOSYSTEM': '1',
    'GIT_CONFIG_GLOBAL': '/dev/null', 'GIT_TERMINAL_PROMPT': '0',
    'GIT_ALLOW_PROTOCOL': 'file',
    'GIT_AUTHOR_NAME': 'Bridge Fixture',
    'GIT_AUTHOR_EMAIL': 'fixture@example.invalid',
    'GIT_COMMITTER_NAME': 'Bridge Fixture',
    'GIT_COMMITTER_EMAIL': 'fixture@example.invalid',
}


def need(condition, reason):
    if not condition:
        raise ValueError(reason)


def protected(path, directory=False):
    for parent in path.parents:
        need(not parent.is_symlink() and parent.is_dir(), 'Redirected or missing parent')
    st = path.lstat()
    need((stat.S_ISDIR(st.st_mode) if directory else stat.S_ISREG(st.st_mode))
         and st.st_uid == 0 and not st.st_mode & 0o022,
         'Expected protected root-owned DEV path')


def check_dev():
    """Strictly verify the fixed DEV config and existing job receipt directory."""
    need(os.geteuid() == 0, 'Apply requires the authorized local root operator')
    for directory in (DEV, APP, STATE):
        protected(directory, directory=True)
    protected(CONFIG)
    data = json.loads(CONFIG.read_text(encoding='utf-8'))
    projects = data.get('projects')
    need(data.get('schema_version') == 4 and data.get('environment') == 'dev'
         and data.get('profile') == 'authoring'
         and data.get('application_root') == str(APP)
         and data.get('project_root') == str(DEV)
         and isinstance(projects, dict)
         and projects.get('blacksheep-bridge', {}).get('repository') == str(APP),
         'Refusing to apply outside this DEV authoring instance')
    need({'test', 'status', 'pull'} <= set(data.get('permissions', [])),
         'DEV instance lacks standalone fixture actions')
    return projects


def git(path, *args):
    cmd = ['git', '-c', 'core.hooksPath=/dev/null', '-c', 'core.fsmonitor=false',
           '-c', 'commit.gpgsign=false', '-c', 'credential.helper=', '-C',
           str(path), *args]
    proc = subprocess.run(cmd, env=GIT_ENV, stdin=subprocess.DEVNULL,
                          capture_output=True, text=True, timeout=30)
    if proc.returncode:
        raise RuntimeError('Fixture Git operation failed: ' + args[0])
    return proc.stdout.rstrip('\n')


def new_dir(path):
    path.mkdir(mode=0o700, exist_ok=False)
    return path


def write_exclusive(path, content):
    with os.fdopen(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600),
                   'w', encoding='utf-8') as stream:
        stream.write(content)


def seed(root, storage, name, scenario):
    repo = new_dir(root / name)
    remote = new_dir(storage / (name + '.git'))
    # symbolic-ref also works with Git versions before --initial-branch.
    git(remote, 'init', '--bare')
    git(remote, 'symbolic-ref', 'HEAD', 'refs/heads/' + BRANCH)
    git(repo, 'init')
    git(repo, 'symbolic-ref', 'HEAD', 'refs/heads/' + BRANCH)
    write_exclusive(repo / 'canary.txt', 'Synthetic standalone test fixture.\n')
    if scenario != 'unsupported':
        new_dir(repo / 'tests')
        new_dir(repo / 'tests/unit')
        write_exclusive(repo / 'tests/__init__.py', '')
        write_exclusive(repo / 'tests/unit/__init__.py', '')
        write_exclusive(repo / TEST_PATH,
                        'import unittest\n\n'
                        'class FixtureTest(unittest.TestCase):\n'
                        '    def test_synthetic_fixture(self):\n'
                        f"        self.assertEqual(1, {1 if scenario == 'passing' else 2})\n")
        write_exclusive(repo / 'bridge-tests.json',
                        json.dumps({'version': 1, 'tests': [TEST_PATH]}, indent=2) + '\n')
    git(repo, 'add', '--all')
    git(repo, 'commit', '-m', 'Standalone test fixture')
    git(repo, 'remote', 'add', 'origin', str(remote))
    git(repo, 'config', '--local', 'credential.helper', '')
    git(repo, 'push', 'origin', 'HEAD:refs/heads/' + BRANCH)
    head = git(repo, 'rev-parse', 'HEAD')
    return repo, remote, head


def verify_seed(repo, remote, head, scenario, state_dir, name):
    """Independent Git and metadata verification; no acceptance/job receipts."""
    need(re.fullmatch(r'[0-9a-f]{40}', head), 'Expected pinned SHA-1 commit')
    need(git(repo, 'rev-parse', '--show-toplevel') == str(repo)
         and git(repo, 'symbolic-ref', '--short', 'HEAD') == BRANCH
         and git(repo, 'rev-parse', 'HEAD') == head
         and git(repo, 'status', '--porcelain') == ''
         and git(repo, 'remote', 'get-url', 'origin') == str(remote)
         and git(remote, 'rev-parse', '--is-bare-repository') == 'true'
         and git(remote, 'rev-parse', 'refs/heads/' + BRANCH) == head,
         'Unexpected initial fixture Git state')
    manifest = repo / 'bridge-tests.json'
    if scenario == 'unsupported':
        need(not os.path.lexists(manifest), 'Unsupported fixture must lack manifest')
    else:
        need(manifest.is_file() and not manifest.is_symlink()
             and json.loads(manifest.read_text()) == {'version': 1, 'tests': [TEST_PATH]}
             and (repo / TEST_PATH).is_file() and not (repo / TEST_PATH).is_symlink(),
             'Unexpected manifest fixture')
    need(not os.path.lexists(repo / 'install.sh'), 'Standalone fixture must not have installer')
    need(not os.path.lexists(state_dir / f'tested-{name}-{head}.json'),
         'Fixture receipt unexpectedly predates the test; reseed a fresh run')


def create_fixtures(root, state_dir, existing, run_id):
    need(re.fullmatch(r'[0-9a-f]{12}', run_id), 'Invalid generated fixture run ID')
    need(root.is_absolute() and not root.is_symlink() and root.is_dir(), 'Invalid fixture root')
    need(state_dir.is_absolute() and not state_dir.is_symlink() and state_dir.is_dir(),
         'Invalid receipt state directory')
    names = {scenario: PREFIX + scenario + '-' + run_id for scenario in SCENARIOS}
    storage = root / (PREFIX + 'storage-' + run_id)
    targets = [storage, *(root / name for name in names.values())]
    need(not any(name in existing for name in names.values())
         and not any(os.path.lexists(path) for path in targets),
         'Fixture path or registered name already exists')
    new_dir(storage)
    projects = {}
    fixtures = {}
    for scenario, name in names.items():
        repo, remote, head = seed(root, storage, name, scenario)
        verify_seed(repo, remote, head, scenario, state_dir, name)
        projects[name] = {'repository': str(repo), 'origin': str(remote),
                          'branch': BRANCH, 'installer': None, 'test_commands': []}
        fixtures[scenario] = {'project': name, 'commit': head}
        if scenario != 'unsupported':
            fixtures[scenario]['state_dir'] = str(state_dir)
    write_exclusive(storage / 'registry-fragment.json',
                    json.dumps({'projects': projects}, indent=2) + '\n')
    # Single-quote delimiters preserve JSON double quotes for systemd.
    value = json.dumps(fixtures, separators=(',', ':'))
    need("'" not in value and '\n' not in value, 'Invalid generated EnvironmentFile value')
    write_exclusive(storage / 'fixture.env',
                    f"BRIDGE_TEST_ALLOW_FIXTURES='1'\n{ENV_KEY}='{value}'\n")
    return storage, projects, fixtures


def self_test():
    with tempfile.TemporaryDirectory(prefix='bridge-standalone-fixture-selftest-') as tmp:
        root = Path(tmp).resolve()
        state = new_dir(root / 'jobs')
        run_id = uuid.uuid4().hex[:12]
        storage, projects, fixtures = create_fixtures(root, state, {}, run_id)
        env = {'PATH': '/usr/bin:/bin', 'HOME': '/nonexistent', 'LANG': 'C',
               'PYTHONDONTWRITEBYTECODE': '1'}
        for scenario, fixture in fixtures.items():
            entry = projects[fixture['project']]
            repo = Path(entry['repository'])
            if scenario != 'unsupported':
                result = subprocess.run(['/usr/bin/python3', '-m', 'unittest', '-q', TEST_MODULE],
                                        cwd=repo, env=env, stdin=subprocess.DEVNULL,
                                        capture_output=True, timeout=30)
                need(result.returncode == (0 if scenario == 'passing' else 1),
                     'Unexpected local synthetic unittest result')
            verify_seed(repo, Path(entry['origin']), fixture['commit'], scenario, state,
                        fixture['project'])
        need(not list(state.iterdir()), 'Provisioner must not create job receipts')
        for filename in ('registry-fragment.json', 'fixture.env'):
            need(stat.S_IMODE((storage / filename).stat().st_mode) == 0o600,
                 'Fixture metadata must be protected mode 0600')
        need(json.loads((storage / 'registry-fragment.json').read_text()) == {'projects': projects},
             'Invalid registry fragment')
        expected_env = ("BRIDGE_TEST_ALLOW_FIXTURES='1'\n"
                        f"{ENV_KEY}='{json.dumps(fixtures, separators=(',', ':'))}'\n")
        need((storage / 'fixture.env').read_text() == expected_env, 'Invalid fixture environment metadata')
        for existing, new_id in (({}, run_id),
                                 ({PREFIX + 'passing-' + 'f' * 12: {}}, 'f' * 12)):
            try:
                create_fixtures(root, state, existing, new_id)
            except ValueError:
                pass
            else:
                raise AssertionError('Expected collision refusal')
    print('PASS: three clean standalone Git fixtures, real passing/failing unittest, unsupported no-manifest, absent receipts, mode-0600 metadata, collision refusal. No DEV data touched.')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--apply', action='store_true', help='Create new fixtures on verified DEV only')
    mode.add_argument('--self-test', action='store_true', help='Run temporary local fixture test')
    args = parser.parse_args()
    if args.self_test:
        self_test()
    elif args.apply:
        existing = check_dev()
        os.umask(0o077)
        storage, _, _ = create_fixtures(DEV, STATE, existing, uuid.uuid4().hex[:12])
        print('Created three exclusively new disposable DEV repositories for AT-API-0044.')
        print('Review and register the fragment:', storage / 'registry-fragment.json')
        print('Use the protected EnvironmentFile for the AT-API-0044 runner:', storage / 'fixture.env')
        print('Registry, worker and job receipts unchanged. Separate operator activation required.')
    else:
        print('DRY RUN - no writes or network calls.')
        print('Would create 3 exclusively new clean disposable DEV Git checkouts and local bare remotes.')
        print('Passing and failing repositories use repository-owned unittest manifests; unsupported has no manifest.')
        print('Would write protected metadata, with no active config changes or test receipts.')
        print('AT-API-0044 only. Installer and multi-endpoint fixtures remain separate.')


if __name__ == '__main__':
    main()
