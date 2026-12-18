#!/usr/bin/env python3
"""Activate a freshly provisioned Git fixture run on the DEV VPS only.

Dry-run by default; --apply is an explicit root-operator maintenance operation.
It installs only this run's DEV worker environment, starts a loopback fixture
server, and restarts the identified DEV deploy worker. Existing configuration
entries are preserved. Pause other DEV clients for the maintenance window.
"""
import argparse
import contextlib
import fcntl
import json
import os
from pathlib import Path
import re
import socket
import stat
import subprocess
import tempfile
import time
from urllib.parse import urlsplit
from urllib.request import build_opener, ProxyHandler
from urllib.error import HTTPError

ROOT = Path('/srv/dev')
APP = ROOT / 'blacksheep-bridge'
CONFIG = APP / 'var/config/instance.json'
PROVISION = APP / 'testing/provision_git_fixtures.py'
JOBS = APP / 'var/jobs'
SOCKET = APP / 'var/run/deploy/deploy.sock'
UNIT = 'blacksheep-deploy-dev.service'
UNIT_PATH = Path('/etc/systemd/system') / UNIT
DROPINS = Path(str(UNIT_PATH) + '.d')
PREFIX = 'acceptance-fixture-'
SCENARIOS = ('git', 'non-fast-forward', 'auth-failure', 'pull-clean',
             'pull-dirty', 'pull-diverged', 'pull-fetch-failure')
KEYS = {'BRIDGE_TEST_ALLOW_FIXTURES', 'BRIDGE_TEST_GIT_PROJECT',
        'BRIDGE_TEST_GIT_REMOTE', 'BRIDGE_TEST_PUSH_FAILURE_PROJECTS',
        'BRIDGE_TEST_PULL_PROJECTS', 'BRIDGE_TEST_JOB_PROJECT'}
ENV = {'PATH': '/usr/sbin:/usr/bin:/sbin:/bin', 'HOME': '/nonexistent',
       'LANG': 'C', 'LC_ALL': 'C', 'GIT_CONFIG_NOSYSTEM': '1',
       'GIT_CONFIG_GLOBAL': '/dev/null', 'GIT_TERMINAL_PROMPT': '0',
       'GIT_ALLOW_PROTOCOL': 'file:http'}


def need(condition, reason):
    if not condition:
        raise ValueError(reason)


def protected(path, directory=False, exact_mode=None):
    """No symlink components; protected root-owned object."""
    for parent in path.parents:
        need(not parent.is_symlink(), 'Redirected path component')
    s = path.lstat()
    need((stat.S_ISDIR(s.st_mode) if directory else stat.S_ISREG(s.st_mode))
         and s.st_uid == 0 and not s.st_mode & 0o022, 'Unprotected or unexpected path')
    if exact_mode is not None:
        need(stat.S_IMODE(s.st_mode) == exact_mode, 'Unexpected protected file mode')
    return s


def parsed_env(raw):
    result = {}
    for line in raw.splitlines():
        m = re.fullmatch(r"([A-Z_]+)='([^']*)'", line)
        need(m and m[1] in KEYS and m[1] not in result, 'Unexpected fixture environment entry')
        result[m[1]] = m[2]
    need(set(result) == KEYS, 'Missing fixture environment keys')
    return result


def fixture_plan(run, fragment, env):
    """Pure validation: only this run, exact paths, commands disabled."""
    need(bool(re.fullmatch(r'[0-9a-f]{12}', run)), 'Invalid fixture run ID')
    storage = ROOT / (PREFIX + 'storage-' + run)
    names = {s: PREFIX + s + '-' + run for s in SCENARIOS}
    repos = {s: ROOT / names[s] for s in SCENARIOS}
    remotes = {s: storage / (names[s] + '.git') for s in SCENARIOS}
    need(set(fragment) == {'projects'} and set(fragment['projects']) == set(names.values()),
         'Registry fragment must contain exactly this run’s seven fixtures')
    projects = fragment['projects']
    auth = urlsplit(projects[names['auth-failure']]['origin'])
    need(auth.scheme == 'http' and auth.hostname == '127.0.0.1' and
         auth.port is not None and 1024 <= auth.port <= 65535 and
         auth.netloc == '127.0.0.1:' + str(auth.port) and
         auth.path == '/' + remotes['auth-failure'].name and not auth.query and not auth.fragment,
         'Authentication origin must be this run’s nonprivileged loopback endpoint')
    auth_url = auth.geturl()
    for s, name in names.items():
        expected = {'repository': str(repos[s]), 'origin': auth_url if s == 'auth-failure' else str(remotes[s]),
                    'branch': 'main', 'installer': None, 'test_commands': []}
        need(projects[name] == expected, 'Unexpected fixture project definition')
    need(env['BRIDGE_TEST_ALLOW_FIXTURES'] == '1' and
         env['BRIDGE_TEST_GIT_PROJECT'] == names['git'] and
         env['BRIDGE_TEST_GIT_REMOTE'] == str(remotes['git']) and
         env['BRIDGE_TEST_JOB_PROJECT'] == names['pull-clean'], 'Fixture environment disagrees with registry')
    pushes = json.loads(env['BRIDGE_TEST_PUSH_FAILURE_PROJECTS'])
    need(pushes == {
        'non_fast_forward': {'project': names['non-fast-forward'], 'remote': str(remotes['non-fast-forward'])},
        'authentication_failure': {'project': names['auth-failure'], 'remote': str(remotes['auth-failure'])},
    }, 'Unexpected push-failure mapping')
    pulls = json.loads(env['BRIDGE_TEST_PULL_PROJECTS'])
    need(set(pulls) == {'clean','dirty','diverged','fetch_failure'}, 'Unexpected pull mapping')
    for s, suffix in (('pull-clean','clean'),('pull-dirty','dirty'),
                      ('pull-diverged','diverged'),('pull-fetch-failure','fetch_failure')):
        expected = {'project': names[s], 'checkout': str(repos[s])}
        if suffix == 'clean':
            target = pulls[suffix].get('expected_commit')
            need(isinstance(target, str) and bool(re.fullmatch(r'[0-9a-f]{40}', target)), 'Invalid expected fixture commit')
            expected['expected_commit'] = target
        need(pulls[suffix] == expected, 'Unexpected pull project definition')
    return storage, names, repos, remotes, auth_url, auth.port, target


def merged_config(original, fragment):
    need(original.get('environment') == 'dev' and original.get('profile') == 'authoring'
         and original.get('schema_version') == 4 and original.get('application_root') == str(APP)
         and original.get('project_root') == str(ROOT), 'Refusing non-DEV configuration')
    existing = original.get('projects')
    need(isinstance(existing, dict) and existing.get('blacksheep-bridge',{}).get('repository') == str(APP),
         'Invalid DEV registry')
    need(not any(n.startswith(PREFIX) for n in existing), 'Existing registered fixture run; refuse collision')
    need(not set(existing) & set(fragment['projects']), 'Existing project collision')
    needed = {'projects','git_status','diff','commit','push','pull','status'}
    need(needed <= set(original.get('permissions', [])), 'Missing DEV fixture permissions')
    return {**original, 'projects': {**existing, **fragment['projects']}}


def cmd(*args, check=True, timeout=30):
    p = subprocess.run(args, env=ENV, stdin=subprocess.DEVNULL, capture_output=True,
                       text=True, timeout=timeout)
    if check and p.returncode:
        # Never output captured service configuration, environment, or credentials.
        raise RuntimeError('Operation failed: ' + Path(args[0]).name + ' ' + args[1])
    return p


def git(repo, *args):
    return cmd('git','-c','core.hooksPath=/dev/null','-c','core.fsmonitor=false',
               '-c','credential.helper=','-C',str(repo),*args).stdout.rstrip('\n')


def worker_properties():
    properties = ('Id','LoadState','ActiveState','FragmentPath','User',
                  'WorkingDirectory','ExecStart','MainPID','DropInPaths')
    out = cmd('systemctl','show',UNIT,*['--property='+p for p in properties]).stdout
    data = dict(line.split('=',1) for line in out.splitlines() if '=' in line)
    needle = '/usr/bin/python3 -u ' + str(APP/'services/deploy_manager.py') + ' --config ' + str(CONFIG)
    need(data.get('Id') == UNIT and data.get('LoadState') == 'loaded' and
         data.get('FragmentPath') == str(UNIT_PATH) and data.get('User') == 'root' and
         data.get('WorkingDirectory') == str(APP) and
         'argv[]=' + needle + ' ;' in data.get('ExecStart',''), 'DEV worker unit identity mismatch')
    protected(UNIT_PATH)
    return data


def active_env(pid):
    need(pid.isdigit() and int(pid)>1, 'DEV worker PID unavailable')
    p = Path('/proc')/pid
    args = (p/'cmdline').read_bytes().split(b'\0')
    expected = [b'/usr/bin/python3',b'-u',os.fsencode(APP/'services/deploy_manager.py'),
                b'--config',os.fsencode(CONFIG),b'']
    need(args == expected, 'Unexpected DEV worker command line')
    # Never print or retain unrelated contents.
    result = {}
    for pair in (p/'environ').read_bytes().split(b'\0'):
        key, sep, value = pair.partition(b'=')
        if sep and key.decode('ascii',errors='ignore') in KEYS:
            result[key.decode('ascii')] = value.decode('utf-8')
    return result


def registry():
    s = SOCKET.lstat()
    need(stat.S_ISSOCK(s.st_mode) and not SOCKET.is_symlink(), 'Unexpected DEV worker socket')
    with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as conn:
        conn.settimeout(4)
        conn.connect(str(SOCKET))
        conn.sendall(b'{"action":"projects","environment":"dev"}\n')
        with conn.makefile('rb') as f:
            raw=f.readline(1024*1024)
    data = json.loads(raw)
    need(data.get('ok') is True and data.get('environment') == 'dev','DEV registry check failed')
    return {p['project'] for p in data['projects']}


def no_jobs():
    for path in JOBS.glob('*.json'):
        if not re.fullmatch(r'[0-9a-f]{32}\.json',path.name):
            continue
        # Worker saves job receipts under umask 0007 (0640/0660),
        # but their parent is root-owned 0700 and blocks group traversal.
        info=path.lstat()
        need(stat.S_ISREG(info.st_mode) and info.st_uid==0 and not info.st_mode & 0o002,
             'Unexpected job receipt path')
        job = json.loads(path.read_text())
        need(job.get('state') not in ('queued','running'), 'Active or queued DEV job; stop other clients and retry')


def write_file(path, data, mode=0o600):
    with os.fdopen(os.open(path, os.O_CREAT|os.O_EXCL|os.O_WRONLY, mode),'wb') as f:
        f.write(data); f.flush(); os.fsync(f.fileno())


def atomic_config(data, info):
    fd, temp = tempfile.mkstemp(prefix='.fixture-activation-',dir=CONFIG.parent)
    try:
        with os.fdopen(fd,'wb') as f:
            os.fchown(f.fileno(),info.st_uid,info.st_gid)
            os.fchmod(f.fileno(),stat.S_IMODE(info.st_mode))
            f.write(data);f.flush();os.fsync(f.fileno())
        os.replace(temp,CONFIG)
        directory_fd=os.open(CONFIG.parent,os.O_RDONLY|os.O_DIRECTORY)
        try: os.fsync(directory_fd)
        finally: os.close(directory_fd)
    finally:
        if os.path.lexists(temp): os.unlink(temp)


def port_free(port):
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',port))


def wait_for(fn, reason, seconds=25):
    deadline=time.monotonic()+seconds
    while time.monotonic()<deadline:
        try:
            if fn(): return
        except (OSError,ValueError,RuntimeError,subprocess.TimeoutExpired):
            pass
        time.sleep(0.5)
    raise RuntimeError(reason)


def activate(run, apply):
    need(os.geteuid()==0,'Authorized VPS root operator required, including validation')
    protected(ROOT,True);protected(APP,True);protected(JOBS,True,0o700)
    protected(PROVISION)
    info=protected(CONFIG);before=CONFIG.read_bytes();original=json.loads(before)
    storage=ROOT/(PREFIX+'storage-'+run)
    protected(storage,True,0o700)
    fragment_file=storage/'registry-fragment.json';env_file=storage/'fixture.env'
    protected(fragment_file,exact_mode=0o600);protected(env_file,exact_mode=0o600)
    fragment=json.loads(fragment_file.read_text());env=parsed_env(env_file.read_text())
    storage,names,repos,remotes,auth_url,port,target=fixture_plan(run,fragment,env)
    after_dict=merged_config(original,fragment)
    after=(json.dumps(after_dict,indent=2,ensure_ascii=False)+'\n').encode()
    for scenario,name in names.items():
        repo=repos[scenario];remote=remotes[scenario]
        protected(repo,True,0o700);protected(repo/'.git',True)
        need(git(repo,'rev-parse','--show-toplevel')==str(repo) and
             git(repo,'symbolic-ref','--short','HEAD')=='main' and
             git(repo,'remote','get-url','origin')==fragment['projects'][name]['origin'],
             'Fixture checkout identity mismatch')
        if scenario=='pull-fetch-failure':
            need(not os.path.lexists(remote),'Fetch-failure remote must be absent')
            remote=Path(str(remote)+'.offline')
        protected(remote,True,0o700)
        need(git(remote,'rev-parse','--is-bare-repository')=='true','Expected fixture-only bare repository')
    need(git(repos['git'],'status','--porcelain').splitlines()==
         ['M  staged.txt',' M unstaged.txt','?? untracked.txt'],'Primary fixture is not fresh')
    need(git(repos['pull-clean'],'rev-parse','HEAD')!=target and
         git(remotes['pull-clean'],'rev-parse','refs/heads/main')==target,'Clean pull fixture is not fresh')
    worker=worker_properties()
    need(worker['ActiveState']=='active','DEV worker must already be running')
    need(not active_env(worker['MainPID']),'Existing fixture environment in DEV worker; refuse replacement')
    need(registry()==set(original['projects']),'Active registry differs from protected configuration')
    no_jobs()
    if os.path.lexists(DROPINS):
        protected(DROPINS,True)
        need(not any(p.name.startswith('90-bridge-git-fixtures-') for p in DROPINS.iterdir()),
             'Another fixture drop-in exists; refuse replacement')
    need('90-bridge-git-fixtures-' not in worker.get('DropInPaths',''),'Another fixture drop-in is loaded')
    dropin=DROPINS/('90-bridge-git-fixtures-'+run+'.conf')
    backup=storage/'instance.json.before-activation'
    need(not os.path.lexists(dropin) and not os.path.lexists(backup),'Existing activation artifacts; refuse overwrite')
    auth_unit='blacksheep-git-auth-dev-'+run+'.service'
    need(cmd('systemctl','show',auth_unit,'--property=LoadState','--value',check=False).stdout.strip()=='not-found',
         'Fixture auth unit already exists')
    port_free(port)
    if not apply:
        print('DRY RUN: DEV unit, seven fresh fixture paths, exact isolated environment, idle worker and free loopback port validated. No changes.')
        return

    os.umask(0o077)
    expected_names=set(after_dict['projects'])
    dropin_data=('[Service]\nEnvironmentFile='+str(env_file)+'\n').encode()
    auth_started=False;worker_stopped=False;config_written=False;dropin_written=False;dropin_dir_created=False
    try:
        with contextlib.ExitStack() as stack:
            # Holding both manager locks prevents acceptance or deploy work
            # while the original worker is stopped for this maintenance step.
            for lock in (JOBS/'deploy.lock',JOBS/'acceptance.lock'):
                fd=os.open(lock,os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600)
                stream=stack.enter_context(os.fdopen(fd,'r+b'))
                fcntl.flock(stream,fcntl.LOCK_EX|fcntl.LOCK_NB)
            no_jobs()
            need(CONFIG.read_bytes()==before,'DEV config changed during preflight')
            worker_stopped=True
            cmd('systemctl','stop',UNIT,timeout=650)
            no_jobs()
            write_file(backup,before)
            if not DROPINS.exists():
                DROPINS.mkdir(mode=0o755);dropin_dir_created=True
            write_file(dropin,dropin_data,0o644);dropin_written=True
            config_written=True
            atomic_config(after,info)
            cmd('systemctl','daemon-reload')
            # The fixed script validates this exact DEV path again. The transient
            # service has no arbitrary parameters and is read-only/loopback only.
            auth_started=True  # even a partial start must be checked on rollback
            cmd('systemd-run','--unit='+auth_unit,'--collect','--property=Type=simple',
                '--property=NoNewPrivileges=yes','--property=ProtectSystem=strict',
                '--property=ProtectHome=yes','--property=PrivateTmp=yes',
                '--property=RestrictAddressFamilies=AF_UNIX AF_INET',
                '/usr/bin/python3',str(PROVISION),'--serve-auth',
                str(remotes['auth-failure']),'--auth-port',str(port))
            def auth_ready():
                expected=git(remotes['auth-failure'],'rev-parse','refs/heads/main')
                observed=git(repos['auth-failure'],'ls-remote','--heads',auth_url,'refs/heads/main')
                if observed != expected+'\trefs/heads/main': return False
                try:
                    build_opener(ProxyHandler({})).open(auth_url+'/info/refs?service=git-receive-pack',timeout=3)
                except HTTPError as error:
                    return error.code==401
                return False
            wait_for(auth_ready,'Fixture read/receive authentication check failed')
            cmd('systemctl','start',UNIT,timeout=60)
            worker_stopped=False
        def verified():
            active=worker_properties()
            return (active['ActiveState']=='active' and registry()==expected_names and
                    active_env(active['MainPID'])==env)
        wait_for(verified,'DEV worker registry or loaded fixture environment did not verify')
    except BaseException as error:
        # Restore only this transaction's files; do not overwrite intervening
        # manual changes. Operator must keep other DEV clients paused.
        failures=[]
        def attempt(fn):
            try: fn()
            except BaseException: failures.append('rollback operation failed')
        if worker_stopped or config_written or dropin_written:
            attempt(lambda: cmd('systemctl','stop',UNIT,timeout=650))
        if auth_started:
            def stop_auth():
                state=cmd('systemctl','show',auth_unit,'--property=LoadState','--value',check=False).stdout.strip()
                if state!='not-found': cmd('systemctl','stop',auth_unit,timeout=30)
            attempt(stop_auth)
        if config_written:
            def restore():
                current=CONFIG.read_bytes()
                need(current in (before,after),'Config changed during activation; manual recovery required')
                if current==after: atomic_config(before,info)
            attempt(restore)
        if dropin_written:
            def remove():
                need(dropin.read_bytes()==dropin_data,'Drop-in changed; manual recovery required')
                dropin.unlink()
            attempt(remove)
        if dropin_dir_created:
            attempt(lambda: DROPINS.rmdir())
        if worker_stopped or config_written or dropin_written:
            attempt(lambda: cmd('systemctl','daemon-reload'))
            if not failures:
                attempt(lambda: cmd('systemctl','start',UNIT,timeout=60))
                attempt(lambda: wait_for(lambda: registry()==set(original['projects']),'Rollback verification failed'))
        if failures:
            raise RuntimeError('Activation failed; automatic rollback incomplete. Keep DEV clients paused and inspect protected backup.') from None
        raise RuntimeError('Activation failed; transaction rolled back. Protected backup retained if created.') from None
    print('PASS: seven disposable fixture projects registered; exact DEV worker environment verified; loopback read-only Git authentication verified.')
    print('DEV fixture activation complete. Protected backup retained. LIVE not accessed.')


def self_test():
    run='012345abcdef';storage=ROOT/(PREFIX+'storage-'+run)
    names={s:PREFIX+s+'-'+run for s in SCENARIOS}
    repos={s:ROOT/names[s] for s in SCENARIOS}
    remotes={s:storage/(names[s]+'.git') for s in SCENARIOS}
    fragment={'projects':{names[s]:{'repository':str(repos[s]),
        'origin':('http://127.0.0.1:18797/'+remotes[s].name if s=='auth-failure' else str(remotes[s])),
        'branch':'main','installer':None,'test_commands':[]} for s in SCENARIOS}}
    env={'BRIDGE_TEST_ALLOW_FIXTURES':'1','BRIDGE_TEST_GIT_PROJECT':names['git'],
        'BRIDGE_TEST_GIT_REMOTE':str(remotes['git']),'BRIDGE_TEST_JOB_PROJECT':names['pull-clean'],
        'BRIDGE_TEST_PUSH_FAILURE_PROJECTS':json.dumps({
            'non_fast_forward':{'project':names['non-fast-forward'],'remote':str(remotes['non-fast-forward'])},
            'authentication_failure':{'project':names['auth-failure'],'remote':str(remotes['auth-failure'])}}),
        'BRIDGE_TEST_PULL_PROJECTS':json.dumps({
            x:{'project':names[s],'checkout':str(repos[s]),**({'expected_commit':'a'*40} if x=='clean' else {})}
            for x,s in (('clean','pull-clean'),('dirty','pull-dirty'),('diverged','pull-diverged'),('fetch_failure','pull-fetch-failure'))})}
    original={'environment':'dev','profile':'authoring','schema_version':4,'application_root':str(APP),
              'project_root':str(ROOT),'permissions':['projects','git_status','diff','commit','push','pull','status'],
              'projects':{'blacksheep-bridge':{'repository':str(APP)},'keep-me':{'repository':'unchanged'}},'other':'unchanged'}
    assert parsed_env(''.join(f"{k}='{v}'\n" for k,v in env.items()))==env
    assert fixture_plan(run,fragment,env)[-1]=='a'*40
    merged=merged_config(original,fragment)
    assert merged['projects']['keep-me']==original['projects']['keep-me'] and len(merged['projects'])==9
    for function,args in ((merged_config,({**original,'environment':'live'},fragment)),
                          (merged_config,(merged,fragment)),
                          (fixture_plan,(run,fragment,{**env,'BRIDGE_TEST_GIT_PROJECT':'real-project'})),
                          (parsed_env,("EVIL='x'\n",))):
        try: function(*args)
        except ValueError: pass
        else: raise AssertionError('Unsafe input accepted')
    print('PASS: exact fixture/EnvironmentFile validation, safe merge, preserved existing projects, rejection of LIVE/collisions/conflicting values. No systemd or VPS operations.')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run')
    parser.add_argument('--apply',action='store_true')
    parser.add_argument('--self-test',action='store_true')
    args=parser.parse_args()
    if args.self_test:
        if args.run or args.apply: parser.error('Self-test cannot be combined with activation')
        self_test()
    else:
        if not args.run or not re.fullmatch(r'[0-9a-f]{12}',args.run): parser.error('Provide --run with the 12-character fixture run ID')
        activate(args.run,args.apply)
