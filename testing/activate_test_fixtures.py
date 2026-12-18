#!/usr/bin/env python3
"""Activate a fresh standalone-test fixture run on the existing DEV VPS.

Dry-run by default; --apply is an explicit root-operator maintenance operation.
Only the three disposable test projects and one additive worker EnvironmentFile
are installed. Existing Git fixtures, drop-ins and configuration are preserved.
Pause all other DEV clients for the maintenance window. LIVE is never accessed.
"""
from __future__ import annotations

import argparse
import contextlib
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import tempfile
from unittest import mock

import activate_git_fixtures as base
import provision_test_fixtures as seed

ROOT = base.ROOT
APP = base.APP
CONFIG = base.CONFIG
JOBS = base.JOBS
UNIT = base.UNIT
DROPINS = base.DROPINS
PREFIX = seed.PREFIX
KEY = seed.ENV_KEY
SCENARIOS = seed.SCENARIOS
need = base.need


def parsed_env(raw):
    result = {}
    for line in raw.splitlines():
        m = re.fullmatch(r"([A-Z_]+)='([^']*)'", line)
        need(m and m[1] in {'BRIDGE_TEST_ALLOW_FIXTURES', KEY} and m[1] not in result,
             'Unexpected standalone runner environment entry')
        result[m[1]] = m[2]
    need(set(result) == {'BRIDGE_TEST_ALLOW_FIXTURES', KEY}
         and result['BRIDGE_TEST_ALLOW_FIXTURES'] == '1', 'Incomplete standalone runner environment')
    return result


def fixture_plan(run, fragment, env):
    """Pure check of exact generated metadata; no arbitrary commands or paths."""
    need(bool(re.fullmatch(r'[0-9a-f]{12}', run)), 'Invalid fixture run ID')
    storage = ROOT / (PREFIX + 'storage-' + run)
    names = {s: PREFIX + s + '-' + run for s in SCENARIOS}
    repos = {s: ROOT / names[s] for s in SCENARIOS}
    remotes = {s: storage / (names[s] + '.git') for s in SCENARIOS}
    need(set(fragment) == {'projects'} and isinstance(fragment['projects'], dict)
         and set(fragment['projects']) == set(names.values()), 'Invalid standalone registry fragment')
    fixtures = json.loads(env[KEY])
    need(isinstance(fixtures, dict) and set(fixtures) == set(SCENARIOS),
         'Invalid standalone test mapping')
    for scenario, name in names.items():
        expected = {'repository': str(repos[scenario]), 'origin': str(remotes[scenario]),
                    'branch': 'main', 'installer': None, 'test_commands': []}
        need(fragment['projects'][name] == expected, 'Unexpected standalone project definition')
        entry = fixtures[scenario]
        need(isinstance(entry, dict), 'Invalid standalone fixture metadata')
        head = entry.get('commit')
        need(isinstance(head, str) and bool(re.fullmatch(r'[0-9a-f]{40}', head)),
             'Fixture must pin an exact SHA-1 commit')
        wanted = {'project': name, 'commit': head}
        if scenario != 'unsupported':
            wanted['state_dir'] = str(JOBS)
        need(entry == wanted, 'Unexpected standalone mapping or receipt directory')
    return storage, names, repos, remotes, fixtures


def merged_config(original, fragment):
    need(original.get('environment') == 'dev' and original.get('profile') == 'authoring'
         and original.get('schema_version') == 4 and original.get('application_root') == str(APP)
         and original.get('project_root') == str(ROOT), 'Refusing non-DEV config')
    existing = original.get('projects')
    need(isinstance(existing, dict) and existing.get('blacksheep-bridge',{}).get('repository') == str(APP),
         'Invalid DEV registry')
    need(not any(n.startswith(PREFIX) for n in existing), 'Existing standalone fixture group; refuse replacement')
    need(not set(existing) & set(fragment['projects']), 'Existing project collision')
    need({'projects', 'test', 'status', 'pull'} <= set(original.get('permissions', [])),
         'Missing DEV standalone fixture permissions')
    return {**original, 'projects': {**existing, **fragment['projects']}}


def standalone_env(pid):
    # Existing helper confirms the exact DEV worker PID/command. Read only the
    # one new key; never print any worker environment or unrelated secrets.
    base.active_env(pid)
    result = {}
    for item in (Path('/proc') / pid / 'environ').read_bytes().split(b'\0'):
        k, sep, v = item.partition(b'=')
        if sep and k == KEY.encode():
            need(KEY not in result, 'Duplicate standalone worker environment entry')
            result[KEY] = v.decode('utf-8')
    return result


def dropin_snapshot(worker):
    result = {}
    for value in worker.get('DropInPaths', '').split():
        path = Path(value)
        need(path.is_absolute() and path not in result, 'Unexpected loaded drop-in path')
        base.protected(path)
        # Compare hashes, not the contents of unrelated drop-ins.
        result[path] = hashlib.sha256(path.read_bytes()).hexdigest()
    return result


def verify_existing_git(worker, original, old_dropins):
    """Confirm and preserve the already activated seven Git fixture entries."""
    old_env = base.active_env(worker['MainPID'])
    need(set(old_env) == base.KEYS, 'Existing Git fixture worker mapping is incomplete')
    m = re.fullmatch(r'acceptance-fixture-git-([0-9a-f]{12})', old_env['BRIDGE_TEST_GIT_PROJECT'])
    need(m, 'Invalid existing Git fixture run')
    run = m[1]
    storage = ROOT / ('acceptance-fixture-storage-' + run)
    base.protected(storage, True, 0o700)
    env_file = storage / 'fixture.env'
    fragment_file = storage / 'registry-fragment.json'
    base.protected(env_file, exact_mode=0o600)
    base.protected(fragment_file, exact_mode=0o600)
    fragment = json.loads(fragment_file.read_text())
    need(base.parsed_env(env_file.read_text()) == old_env, 'Loaded Git worker environment changed')
    base.fixture_plan(run, fragment, old_env)
    need(all(original['projects'].get(name) == entry for name, entry in fragment['projects'].items()),
         'Existing Git fixture registry changed')
    dropin = DROPINS / ('90-bridge-git-fixtures-' + run + '.conf')
    need(dropin in old_dropins and dropin.read_bytes() ==
         ('[Service]\nEnvironmentFile=' + str(env_file) + '\n').encode(),
         'Existing Git fixture service drop-in changed')
    return old_env


def verify_checkout(repo, remote, fixture, scenario):
    base.protected(repo, True, 0o700)
    base.protected(repo / '.git', True)
    base.protected(remote, True, 0o700)
    seed.verify_seed(repo, remote, fixture['commit'], scenario, JOBS, fixture['project'])
    files = {'canary.txt'}
    need((repo/'canary.txt').read_text() == 'Synthetic standalone test fixture.\n',
         'Unexpected standalone fixture canary')
    if scenario != 'unsupported':
        files |= {'tests/__init__.py', 'tests/unit/__init__.py', seed.TEST_PATH, 'bridge-tests.json'}
        expected = ('import unittest\n\nclass FixtureTest(unittest.TestCase):\n'
                    '    def test_synthetic_fixture(self):\n'
                    f"        self.assertEqual(1, {1 if scenario == 'passing' else 2})\n")
        need((repo / seed.TEST_PATH).read_text() == expected
             and (repo / 'tests/__init__.py').read_bytes() == b''
             and (repo / 'tests/unit/__init__.py').read_bytes() == b'',
             'Unexpected standalone fixture test code')
    need(set(seed.git(repo, 'ls-files').splitlines()) == files, 'Unexpected standalone fixture checkout files')
    for name in files:
        base.protected(repo / name)


def exclusive_atomic(path, data, mode=0o600):
    """Never overwrite a destination, even if another local operator raced."""
    fd, temporary = tempfile.mkstemp(prefix='.fixture-activation-', dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as stream:
            os.fchmod(stream.fileno(), mode)
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.link(temporary, path, follow_symlinks=False)
        sync_directory(path.parent)
    finally:
        if os.path.lexists(temporary):
            os.unlink(temporary)


def sync_directory(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def remove_exact(path, data):
    if os.path.lexists(path):
        base.protected(path)
        need(path.read_bytes() == data, 'New activation artifact changed; manual recovery required')
        path.unlink()
        sync_directory(path.parent)


@contextlib.contextmanager
def locked():
    with contextlib.ExitStack() as stack:
        for path in (JOBS/'deploy.lock', JOBS/'acceptance.lock'):
            fd = os.open(path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
            stream = stack.enter_context(os.fdopen(fd, 'r+b'))
            st = os.fstat(stream.fileno())
            need(stat.S_ISREG(st.st_mode) and st.st_uid == 0 and not st.st_mode & 0o002,
                 'Unexpected DEV lock file')
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def verified(plan, new):
    worker = base.worker_properties()
    expected_dict = plan['after_dict'] if new else plan['original']
    expected_bytes = plan['after'] if new else plan['before']
    dropins = dict(plan['old_dropins'])
    expected_env = {}
    if new:
        dropins[plan['dropin']] = hashlib.sha256(plan['dropin_data']).hexdigest()
        expected_env = {KEY: plan['env'][KEY]}
        if plan['worker_env'].read_bytes() != plan['worker_env_data']:
            return False
    return (worker['ActiveState'] == 'active' and CONFIG.read_bytes() == expected_bytes
            and base.registry() == set(expected_dict['projects'])
            and base.active_env(worker['MainPID']) == plan['old_env']
            and standalone_env(worker['MainPID']) == expected_env
            and dropin_snapshot(worker) == dropins)


def rollback(plan):
    """Restore only our own additive changes, or fail closed for manual recovery."""
    base.cmd('systemctl', 'stop', UNIT, timeout=650)
    current = CONFIG.read_bytes()
    need(current in (plan['before'], plan['after']), 'DEV configuration changed externally')
    if current == plan['after']:
        base.atomic_config(plan['before'], plan['info'])
    remove_exact(plan['dropin'], plan['dropin_data'])
    remove_exact(plan['worker_env'], plan['worker_env_data'])
    base.cmd('systemctl', 'daemon-reload')
    base.cmd('systemctl', 'start', UNIT, timeout=60)
    base.wait_for(lambda: verified(plan, False), 'Rollback did not restore original DEV state')


def transact(plan):
    with locked():
        base.no_jobs()
        need(verified(plan, False), 'DEV state changed after preflight')
        need(not any(os.path.lexists(plan[k]) for k in ('backup','worker_env','dropin')),
             'Activation paths already exist; refuse replacement')
        try:
            base.cmd('systemctl', 'stop', UNIT, timeout=650)
            base.no_jobs()
            need(CONFIG.read_bytes() == plan['before'], 'DEV config changed during service stop')
            exclusive_atomic(plan['backup'], plan['before'])
            exclusive_atomic(plan['worker_env'], plan['worker_env_data'])
            exclusive_atomic(plan['dropin'], plan['dropin_data'], mode=0o644)
            base.atomic_config(plan['after'], plan['info'])
            base.cmd('systemctl', 'daemon-reload')
            base.cmd('systemctl', 'start', UNIT, timeout=60)
            base.wait_for(lambda: verified(plan, True), 'DEV worker or loaded fixture mapping did not verify')
        except BaseException:
            try:
                rollback(plan)
            except BaseException:
                raise RuntimeError('Activation failed; automatic rollback incomplete. Keep DEV clients paused and inspect protected backup.') from None
            raise RuntimeError('Activation failed; original DEV registry, Git environment and drop-ins restored. Protected backup retained if created.') from None


def activate(run, apply):
    need(os.geteuid() == 0, 'Authorized VPS root operator required, including validation')
    base.protected(ROOT, True); base.protected(APP, True); base.protected(JOBS, True, 0o700)
    base.protected(APP/'testing/provision_test_fixtures.py')
    base.protected(APP/'testing/activate_git_fixtures.py')
    info = base.protected(CONFIG)
    before = CONFIG.read_bytes()
    original = json.loads(before)

    storage = ROOT / (PREFIX + 'storage-' + run)
    base.protected(storage, True, 0o700)
    fragment_file = storage/'registry-fragment.json'
    env_file = storage/'fixture.env'
    base.protected(fragment_file, exact_mode=0o600)
    base.protected(env_file, exact_mode=0o600)
    fragment = json.loads(fragment_file.read_text())
    env = parsed_env(env_file.read_text())
    storage, names, repos, remotes, fixtures = fixture_plan(run, fragment, env)
    after_dict = merged_config(original, fragment)
    after = (json.dumps(after_dict, indent=2, ensure_ascii=False) + '\n').encode()
    for scenario in SCENARIOS:
        verify_checkout(repos[scenario], remotes[scenario], fixtures[scenario], scenario)

    worker = base.worker_properties()
    need(worker['ActiveState'] == 'active', 'DEV worker must already be running')
    need(not standalone_env(worker['MainPID']), 'Existing standalone worker mapping; refuse replacement')
    base.protected(DROPINS, True)
    old_dropins = dropin_snapshot(worker)
    old_env = verify_existing_git(worker, original, old_dropins)
    need(base.registry() == set(original['projects']), 'Active registry differs from protected configuration')
    base.no_jobs()
    need(not any(path.name.startswith('91-bridge-test-fixtures-') for path in DROPINS.iterdir()),
         'Existing standalone fixture drop-in; refuse replacement')
    worker_env = storage/'worker.env'
    dropin = DROPINS/('91-bridge-test-fixtures-' + run + '.conf')
    backup = storage/'instance.json.before-activation'
    # The runner fixture.env enables fixtures; the additive worker env contains
    # only the standalone map and cannot overwrite the existing Git allow flag.
    worker_env_data = f"{KEY}='{env[KEY]}'\n".encode()
    dropin_data = ('[Service]\nEnvironmentFile=' + str(worker_env) + '\n').encode()
    plan = locals().copy()
    need(not any(os.path.lexists(plan[k]) for k in ('worker_env','dropin','backup')),
         'Existing standalone activation artifact; refuse overwrite')
    need(verified(plan, False), 'DEV state changed during preflight')
    if not apply:
        print('DRY RUN: three fresh standalone fixtures, protected metadata, existing seven Git fixtures, idle DEV worker and additive environment validated. No changes.')
        return

    os.umask(0o077)
    transact(plan)
    print('PASS: three disposable standalone projects registered; original Git fixture environment and drop-ins preserved; standalone mapping loaded and DEV registry verified.')
    print('DEV fixture activation complete. Protected backup retained. LIVE not accessed.')


def self_test():
    run = '012345abcdef'
    storage = ROOT / (PREFIX+'storage-'+run)
    fragment = {'projects': {}}
    fixtures = {}
    for scenario in SCENARIOS:
        name = PREFIX+scenario+'-'+run
        fragment['projects'][name] = {'repository':str(ROOT/name),'origin':str(storage/(name+'.git')),
                                     'branch':'main','installer':None,'test_commands':[]}
        fixtures[scenario] = {'project':name,'commit':'a'*40,
                              **({'state_dir':str(JOBS)} if scenario != 'unsupported' else {})}
    env = parsed_env(f"BRIDGE_TEST_ALLOW_FIXTURES='1'\n{KEY}='{json.dumps(fixtures)}'\n")
    fixture_plan(run, fragment, env)
    original = {'schema_version':4,'environment':'dev','profile':'authoring','application_root':str(APP),
                'project_root':str(ROOT),'permissions':['projects','status','test','pull'],
                'projects':{'blacksheep-bridge':{'repository':str(APP)},
                            **{'acceptance-fixture-'+x+'-fedcba654321':{'keep':x} for x in base.SCENARIOS}},
                'untouched':'canary'}
    merged = merged_config(original,fragment)
    assert all(merged['projects'][k] == v for k,v in original['projects'].items())
    assert len(merged['projects']) == len(original['projects']) + 3 and merged['untouched'] == 'canary'
    for fn,args in ((merged_config,({**original,'environment':'live'},fragment)),
                    (merged_config,(merged,fragment)),
                    (fixture_plan,(run,fragment,{KEY:'{}'})),
                    (parsed_env,(f"{KEY}='{{}}'\nEVIL='true'\n",))):
        try: fn(*args)
        except (ValueError, KeyError): pass
        else: raise AssertionError('Unsafe input accepted')

    # Exercise exact on-disk changes and a simulated service verification failure.
    # No root, systemd, VPS paths or network operations are used in this test.
    with tempfile.TemporaryDirectory(prefix='bridge-standalone-activate-selftest-') as tmp:
        root=Path(tmp)
        config=root/'instance.json'
        old_dropin=root/'existing.conf'
        old_dropin.write_bytes(b'old Git fixture drop-in')
        config.write_bytes(b'original')
        plan={'before':b'original','after':b'new','info':None,'backup':root/'backup',
              'worker_env':root/'worker.env','worker_env_data':b'standalone map',
              'dropin':root/'new.conf','dropin_data':b'new drop-in'}
        def simulate_verify(p,new):
            return False if new else config.read_bytes()==b'original' and not p['dropin'].exists()
        def fake_wait(fn, reason):
            need(fn(), reason)
        with mock.patch.dict(globals(), {'CONFIG':config, 'locked':contextlib.nullcontext,
                                         'verified':simulate_verify}), \
             mock.patch.object(base,'no_jobs'), mock.patch.object(base,'cmd'), \
             mock.patch.object(base,'atomic_config',side_effect=lambda data,_:config.write_bytes(data)), \
             mock.patch.object(base,'wait_for',side_effect=fake_wait), \
             mock.patch.object(base,'protected'):
            try: transact(plan)
            except RuntimeError as err: assert 'restored' in str(err)
            else: raise AssertionError('Expected simulated activation failure')
        assert config.read_bytes()==b'original' and old_dropin.read_bytes()==b'old Git fixture drop-in'
        assert plan['backup'].read_bytes()==b'original' and stat.S_IMODE(plan['backup'].stat().st_mode)==0o600
        assert not plan['worker_env'].exists() and not plan['dropin'].exists()
        try: exclusive_atomic(plan['backup'], b'overwrite')
        except FileExistsError: pass
        else: raise AssertionError('Exclusive backup overwrite accepted')
    print('PASS: exact three-project metadata, preserved seven fixture entries, invalid/LIVE/collision rejection, protected additive files, simulated activation failure with verified rollback. No VPS/systemd operations.')


if __name__ == '__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run')
    parser.add_argument('--apply',action='store_true')
    parser.add_argument('--self-test',action='store_true')
    args=parser.parse_args()
    if args.self_test:
        if args.run or args.apply: parser.error('Self-test cannot be combined with activation')
        self_test()
    else:
        if not args.run or not re.fullmatch(r'[0-9a-f]{12}',args.run):
            parser.error('Provide --run with 12-character fixture run ID')
        activate(args.run,args.apply)
