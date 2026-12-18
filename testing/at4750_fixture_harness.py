#!/usr/bin/env python3
"""Disposable AT-API-0047 and AT-API-0050 fixture harness.

Worker verification: python3 at4750_fixture_harness.py --bridge-source /path/to/bridge --self-test
Exact REST cases:   python3 at4750_fixture_harness.py --bridge-source /path/to/bridge --acceptance

Creates two independent fresh Bridge copies in a private temporary directory.
Never changes the supplied source, existing Bridge instances, DNS, Apache,
systemd, VPS registry or LIVE. Run as an ordinary non-root user. Exact mode
requires full reviewed Bridge source, PHP CLI, and local Unix/TCP sockets.
Without sockets, self-test uses two actual Registry instances; that verifies
worker semantics, NOT HTTP response codes/headers, diagnostic/PHP or live isolation.
"""
from __future__ import annotations

import argparse
import base64
import contextlib
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import secrets
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request

AUTHORING = ('projects','status','pull','read','write','diff','commit','push')
DEPLOYMENT = ('projects','status','pull','install')
CASES = ('AT-API-0047','AT-API-0050')
TERM = ('succeeded','failed','interrupted')
ISOLATION = ('acceptance-fixture-isolation-a','acceptance-fixture-isolation-b')
WORKFLOW = 'acceptance-fixture-workflow'


def require(condition, detail):
    if not condition:
        raise RuntimeError(detail)


def private_env(root):
    home = root / 'home'
    home.mkdir(mode=0o700)
    # No real credentials, API tokens, proxies, or Git/SSH defaults inherited.
    return {'PATH':os.defpath+':/usr/local/bin','HOME':str(home),'LANG':'C.UTF-8',
            'PYTHONDONTWRITEBYTECODE':'1','GIT_CONFIG_NOSYSTEM':'1',
            'GIT_CONFIG_GLOBAL':'/dev/null','GIT_TERMINAL_PROMPT':'0',
            'GIT_ALLOW_PROTOCOL':'file','NO_PROXY':'127.0.0.1'}


def git(repo, env, *args):
    result = subprocess.run(['git','-c','core.hooksPath=/dev/null','-c',
        'core.fsmonitor=false','-c','commit.gpgsign=false','-c','credential.helper=',
        '-C',str(repo),*args], env=env, stdin=subprocess.DEVNULL,
        capture_output=True,text=True,timeout=30)
    require(result.returncode == 0, 'Fixture-only Git operation failed: '+args[0])
    return result.stdout.strip()


def init(repo, remote, env):
    repo.mkdir(parents=True)
    remote.mkdir(parents=True)
    # Git 2.25 compatible: no git init -b / --initial-branch.
    git(remote,env,'init','--bare')
    git(remote,env,'symbolic-ref','HEAD','refs/heads/main')
    git(repo,env,'init')
    git(repo,env,'symbolic-ref','HEAD','refs/heads/main')
    git(repo,env,'remote','add','origin',str(remote))


def commit(repo, env, message):
    git(repo,env,'add','--all')
    git(repo,env,'-c','user.name=Acceptance Fixture','-c',
        'user.email=acceptance@example.invalid','commit','-m',message)
    return git(repo,env,'rev-parse','HEAD')


def entry(repo, remote, installer=False):
    data={'repository':str(repo),'origin':str(remote),'branch':'main','test_commands':[]}
    if installer: data['installer']='install.sh'
    return data


def write_private(path, value):
    with os.fdopen(os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600),'w',encoding='utf-8') as fp:
        fp.write(value)


def copy_source(source, dest, full):
    required=('services/deploy_manager.py','services/file_access.py',
              'services/repository_tests.py','services/diagnostic_service.py')
    for rel in required:
        require((source/rel).is_file() and not (source/rel).is_symlink(),
                'Missing reviewed Bridge source: '+rel)
    dirs=('services','public','lib','templates','testing') if full else ('services',)
    # Only ordinary reviewed source entries; skip runtime, reports and secrets.
    def ignore(_, names):
        return {name for name in names if name in {
            '.git','var','secrets','.ssh','__pycache__','reports','node_modules'}
            or name.startswith('.env') or name.endswith(('.pyc','.pem','.key'))}
    for dirname in dirs:
        path=source/dirname
        require(path.is_dir() and not path.is_symlink(),'Missing source folder: '+dirname)
        for parent, kids, files in os.walk(path,followlinks=False):
            excluded=ignore(parent,kids+files)
            kids[:]=[k for k in kids if k not in excluded]
            for name in kids+[f for f in files if f not in excluded]:
                p=Path(parent)/name
                require(not p.is_symlink() and (p.is_file() or p.is_dir()),
                        'Unexpected nonregular reviewed source path')
        shutil.copytree(path,dest/dirname,ignore=ignore)
    if full:
        for name in ('tools.manifest.json','tools.manifest.schema.json'):
            p=source/name
            require(p.is_file() and not p.is_symlink(),'Missing reviewed manifest')
            shutil.copyfile(p,dest/name)


def make_instance(source, root, role, env, full, port):
    # Paths deliberately short enough for Unix socket pathname length.
    home=root/role
    projects, remotes=home/'p', home/'r'
    bridge=projects/'blacksheep-bridge'
    bridge_remote=remotes/'bridge.git'
    init(bridge,bridge_remote,env)
    copy_source(source,bridge,full)
    (bridge/'.gitignore').write_text('var/\n__pycache__/\n*.pyc\ntesting/reports/\n')
    commit(bridge,env,'Reviewed Bridge fixture source')
    git(bridge,env,'push','origin','main')
    state=bridge/'var/jobs';config_path=bridge/'var/config/instance.json'
    for path in (state,config_path.parent,bridge/'var/run/deploy',bridge/'var/run/diagnostic'):
        path.mkdir(parents=True,mode=0o700)
    secrets_root=home/'s'; token_dir=secrets_root/'blacksheep-bridge'
    token_dir.mkdir(parents=True,mode=0o700)
    token=secrets.token_urlsafe(40)
    write_private(token_dir/'token',token)
    profile='authoring' if role=='dev' else 'deployment'
    environment='test' if role=='dev' else 'staging'
    config={'schema_version':4,'environment':environment,'profile':profile,
        'application_root':str(bridge),'project_root':str(projects),
        'api_url':f'http://127.0.0.1:{port}','secrets_root':str(secrets_root),
        'permissions':list(AUTHORING if role=='dev' else DEPLOYMENT),
        'auto_test_install':True,'allow_http_deployment':True,
        'allow_diagnostic_commands':False,'projects':{'blacksheep-bridge':entry(bridge,bridge_remote)}}
    markers={}
    for project in ISOLATION:
        checkout,remote=projects/project,remotes/(project+'.git')
        init(checkout,remote,env)
        marker=f'isolated-{role}-{project}-{secrets.token_hex(8)}\n'
        (checkout/'isolation-marker.txt').write_text(marker,encoding='utf-8')
        commit(checkout,env,'Independent isolation marker')
        git(checkout,env,'push','origin','main')
        config['projects'][project]=entry(checkout,remote)
        markers[project]=marker
    return {'role':role,'bridge':bridge,'projects':projects,'config':config,
        'config_path':config_path,'state':state,'port':port,'token':token,
        'markers':markers,'url':config['api_url'],'sock':bridge/'var/run/deploy/deploy.sock'}


def workflow(dev, deployment, root, env):
    repo=dev['projects']/WORKFLOW
    remote=root/'workflow.git'
    init(repo,remote,env)
    (repo/'.gitignore').write_text('.env\n__pycache__/\n*.pyc\n')
    (repo/'workflow.txt').write_text('Disposable initial workflow\n')
    (repo/'install.sh').write_text(
        '#!/bin/bash\nset -eu\ntest -s workflow.txt\nprintf "%s\\n" "Disposable install complete"\n')
    head=commit(repo,env,'Seed workflow and sacrificial installer')
    git(repo,env,'push','origin','main')
    checkout=deployment['projects']/WORKFLOW
    checkout.mkdir()
    git(checkout,env,'clone','--branch','main',str(remote),'.')
    require(git(checkout,env,'rev-parse','HEAD')==head,'Workflow clone differs')
    canary=secrets.token_urlsafe(32)
    for path in (repo,checkout):
        write_private(path/'.env','PRIVATE_CANARY='+canary+'\n')
        require(git(path,env,'status','--porcelain')=='','Canary must be ignored, not committed')
        require(git(path,env,'ls-files','--','.env')=='','Canary must not be tracked')
    for instance,path in ((dev,repo),(deployment,checkout)):
        instance['config']['projects'][WORKFLOW]=entry(path,remote,installer=True)
        write_private(instance['config_path'],json.dumps(instance['config']))
    return {'project':WORKFLOW,'secret_canary':canary,'remote':str(remote),'branch':'main',
        'dev':{'url':dev['url'],'token_env':'BRIDGE_TEST_WORKFLOW_DEV_TOKEN'},
        'deployment':{'url':deployment['url'],'token_env':'BRIDGE_TEST_WORKFLOW_DEPLOYMENT_TOKEN'},
        'deployment_checkout':str(checkout)}


def isolation_metadata(dev, peer):
    return {'project':ISOLATION[0],'other_project':ISOLATION[1],
        'environment':dev['config']['environment'],'markers':dev['markers'],
        'peer':{'url':peer['url'],'environment':peer['config']['environment'],
                'token_env':'BRIDGE_TEST_PEER_TOKEN','markers':peer['markers']}}


@contextlib.contextmanager
def process(command,cwd,env,log):
    with log.open('wb') as stream:
        child=subprocess.Popen(command,cwd=cwd,env=env,stdin=subprocess.DEVNULL,
                stdout=stream,stderr=subprocess.STDOUT,start_new_session=True)
        try:
            yield child
        finally:
            if child.poll() is None:
                os.killpg(child.pid,signal.SIGTERM)
                try: child.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    os.killpg(child.pid,signal.SIGKILL);child.wait()


def socket_request(path, fields):
    with socket.socket(socket.AF_UNIX) as conn:
        conn.settimeout(4)
        conn.connect(str(path))
        conn.sendall(json.dumps(fields).encode()+b'\n')
        with conn.makefile('rb') as stream:
            return json.loads(stream.readline())


def request(client, secrets_to_check=(), **fields):
    try:
        response=client(fields) if callable(client) else socket_request(client,fields)
    except ValueError as exc:
        # Registry direct mode returns errors as exceptions; no PHP status claim.
        response={'ok':False,'error':str(exc)}
    rendered=json.dumps(response,ensure_ascii=False)
    require(all(secret not in rendered for secret in secrets_to_check),
            'Worker response exposed synthetic secret')
    return response


def wait_job(client, project, submitted, hidden):
    require(submitted.get('ok') is True,'Fixture job submission rejected')
    job_id=submitted['job_id']
    deadline=time.monotonic()+35
    while time.monotonic()<deadline:
        reply=request(client,hidden,action='status',project=project,job_id=job_id)
        require(reply.get('ok') is True,'Fixture status rejected')
        job=reply['job']
        require(job.get('project')==project,'Cross-project job response')
        if job['state'] in TERM:return job
        time.sleep(0.05)
    raise RuntimeError('Fixture job did not finish')


def ok(client,hidden,**fields):
    reply=request(client,hidden,**fields)
    require(reply.get('ok') is True,'Expected worker success: '+fields['action'])
    return reply


def denied(client,hidden,**fields):
    require(request(client,hidden,**fields).get('ok') is False,
            'Invalid isolation/secret request unexpectedly succeeded')


def check_workers(dev, peer, clients, fixture, env):
    hidden=(dev['token'],peer['token'],fixture['secret_canary'])
    seen=[]
    for idx,instance in enumerate((dev,peer)):
        c=clients[idx]
        registered=ok(c,hidden,action='projects')
        require(registered['environment']==instance['config']['environment'],'Environment leakage/mismatch')
        entries={p['project']:p for p in registered['projects']}
        for project in ISOLATION:
            require(project in entries and 'pull' in entries[project]['actions'],'Missing isolation project/pull')
            job=wait_job(c,project,ok(c,hidden,action='pull',project=project),hidden)
            require(job['state']=='succeeded','Independent fixture pull failed')
            seen.append((idx,project,job['job_id']))
            wrong=ISOLATION[1] if project==ISOLATION[0] else ISOLATION[0]
            denied(c,hidden,action='status',project=wrong,job_id=job['job_id'])
            if 'read' in entries[project]['actions']:
                result=ok(c,hidden,action='read',project=project,path='isolation-marker.txt')
                require(base64.b64decode(result['content'],validate=True).decode()==instance['markers'][project],
                        'Isolation marker belongs to wrong repository')
            else: denied(c,hidden,action='read',project=project,path='isolation-marker.txt')
        denied(c,hidden,action='status',project=ISOLATION[0],
               environment='acceptance-wrong-environment',job_id=job['job_id'])
    require(len({x[2] for x in seen})==4,'Duplicate independent job IDs')
    for idx,project,job in seen:
        denied(clients[1-idx],hidden,action='status',project=project,job_id=job)
        original=ok(clients[idx],hidden,action='status',project=project,job_id=job)
        require(original['job']['state']=='succeeded','Original job changed')
    author,deploy=clients
    for c in clients:
        require(WORKFLOW in {p['project'] for p in ok(c,hidden,action='projects')['projects']},
                'Workflow project missing')
    denied(author,hidden,action='read',project=WORKFLOW,path='.env')
    content=('Workflow acceptance '+secrets.token_hex(16)+'\n').encode()
    original=ok(author,hidden,action='read',project=WORKFLOW,path='workflow.txt')
    written=ok(author,hidden,action='write',project=WORKFLOW,path='workflow.txt',
               expected_sha256=original['sha256'],encoding='base64',content=base64.b64encode(content).decode())
    require(written['sha256']==hashlib.sha256(content).hexdigest(),'Write hash differs')
    readback=ok(author,hidden,action='read',project=WORKFLOW,path='workflow.txt')
    require(base64.b64decode(readback['content'],validate=True)==content,'Readback differs')
    review=ok(author,hidden,action='diff',project=WORKFLOW,paths=['workflow.txt'])
    result=wait_job(author,WORKFLOW,ok(author,hidden,action='commit',project=WORKFLOW,
        paths=['workflow.txt'],expected_head=review['head'],expected_snapshot=review['snapshot'],
        message='Disposable workflow acceptance',
        author={'name':'Bridge Acceptance','email':'acceptance@example.invalid'}),hidden)
    commit_hash=result.get('commit')
    require(result['state']=='succeeded' and commit_hash and commit_hash!=review['head'],'Scoped commit failed')
    pushed=wait_job(author,WORKFLOW,ok(author,hidden,action='push',project=WORKFLOW,expected_head=commit_hash),hidden)
    require(pushed['state']=='succeeded' and pushed.get('commit')==commit_hash,'Push failed')
    repo=dev['projects']/WORKFLOW
    require(git(repo,env,'ls-remote','--heads',fixture['remote'],'refs/heads/main')==commit_hash+'\trefs/heads/main',
            'Independent remote observation differs')
    pulled=wait_job(deploy,WORKFLOW,ok(deploy,hidden,action='pull',project=WORKFLOW),hidden)
    require(pulled['state']=='succeeded' and pulled.get('commit')==commit_hash,'Pinned deployment pull failed')
    installed=wait_job(deploy,WORKFLOW,ok(deploy,hidden,action='install',project=WORKFLOW,commit=commit_hash),hidden)
    require(installed['state']=='succeeded' and installed.get('commit')==commit_hash
            and installed.get('installer_exit_code')==0,'Sacrificial pinned install failed')
    checkout=Path(fixture['deployment_checkout'])
    require((checkout/'workflow.txt').read_bytes()==content,'Deployment checkout differs')
    for path in (repo,checkout):
        require((path/'.env').read_text()=='PRIVATE_CANARY='+fixture['secret_canary']+'\n',
                'Synthetic private canary changed')
        require(git(path,env,'ls-files','--','.env')=='','Private canary accidentally committed')
    return {'AT-API-0047-worker-semantics':'PASS','AT-API-0050-worker-semantics':'PASS'}


def wait_ready(predicate,child,label):
    deadline=time.monotonic()+12
    while time.monotonic()<deadline:
        require(child.poll() is None,label+' exited')
        try:
            if predicate():return
        except (OSError,ValueError,RuntimeError):pass
        time.sleep(0.05)
    raise RuntimeError(label+' not ready')


def registry_client(instance):
    path=instance['bridge']/'services/deploy_manager.py'
    spec=importlib.util.spec_from_file_location('fixture_worker_'+instance['role'],path)
    require(spec and spec.loader,'Cannot load reviewed worker module')
    module=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.Registry(instance['config'],instance['state']).request


@contextlib.contextmanager
def env_scope(env):
    old=dict(os.environ)
    try:
        os.environ.clear();os.environ.update(env);yield
    finally:
        os.environ.clear();os.environ.update(old)


def supports_unix():
    try:
        with socket.socket(socket.AF_UNIX):return True
    except OSError:return False


def free_ports():
    with socket.socket() as a,socket.socket() as b:
        a.bind(('127.0.0.1',0));b.bind(('127.0.0.1',0))
        return (a.getsockname()[1],b.getsockname()[1])


def start_worker(stack,instance,env,root):
    bridge=instance['bridge']
    child=stack.enter_context(process([sys.executable,'-u',str(bridge/'services/deploy_manager.py'),
        '--config',str(instance['config_path'])],bridge,env,root/(instance['role']+'-worker.log')))
    wait_ready(lambda: socket_request(instance['sock'],{'action':'projects'}).get('ok') is True,
               child,'Fixture worker')
    return instance['sock']


def start_http(stack,instance,env,root):
    bridge=instance['bridge'];role=instance['role']
    diagnostic=stack.enter_context(process([sys.executable,'-u',str(bridge/'services/diagnostic_service.py'),
        '--config',str(instance['config_path'])],bridge,env,root/(role+'-diagnostic.log')))
    wait_ready(lambda:(bridge/'var/run/diagnostic/bridge.sock').exists(),diagnostic,'Fixture diagnostic')
    php=stack.enter_context(process([shutil.which('php'),'-S','127.0.0.1:'+str(instance['port']),
        '-t',str(bridge/'public')],bridge,env,root/(role+'-php.log')))
    def ready():
        with urllib.request.urlopen(instance['url'],timeout=1) as response:
            return json.load(response).get('environment')==instance['config']['environment']
    wait_ready(ready,php,'Fixture loopback PHP')


def exact_cases(dev,peer,fixture,env,selected):
    test_env=dict(env,BRIDGE_TEST_TOKEN=dev['token'],BRIDGE_TEST_PEER_TOKEN=peer['token'],
        BRIDGE_TEST_WORKFLOW_DEV_TOKEN=dev['token'],
        BRIDGE_TEST_WORKFLOW_DEPLOYMENT_TOKEN=peer['token'],
        BRIDGE_TEST_ALLOW_FIXTURES='1',BRIDGE_TEST_ISOLATION=json.dumps(isolation_metadata(dev,peer)),
        BRIDGE_TEST_WORKFLOW=json.dumps(fixture))
    results={}
    for case in selected:
        # This is the original catalog test, no rewritten HTTP assertions.
        before=set((dev['bridge']/'testing/reports').glob('run-*.json'))
        completed=subprocess.run([sys.executable,str(dev['bridge']/'testing/play.py'),
            '--playbook','acceptance','--test',case,'--host','dev','--url',dev['url']],
            cwd=dev['bridge'],env=test_env,stdin=subprocess.DEVNULL,
            capture_output=True,text=True,timeout=240)
        text=completed.stdout+'\n'+completed.stderr
        for secret in (dev['token'],peer['token'],fixture['secret_canary']):
            text=text.replace(secret,'[REDACTED]')
        if completed.returncode:
            print(text[-3000:],file=sys.stderr)
            raise RuntimeError(case+' exact acceptance runner failed')
        reports=set((dev['bridge']/'testing/reports').glob('run-*.json'))-before
        require(len(reports)==1,'Expected one new isolated catalog report')
        report=json.loads(next(iter(reports)).read_text())
        tests=report.get('tests')
        require(isinstance(tests,list) and len(tests)==1 and tests[0].get('id')==case
                and tests[0].get('result')=='PASS' and report.get('terminal_status')=='COMPLETED',
                case+' did not return an actual completed PASS')
        results[case]={'result':'PASS','duration_seconds':tests[0]['duration_seconds']}
    return results


def run(source,acceptance,selected):
    require(not acceptance or supports_unix(),'Exact REST mode requires Unix socket access')
    require(not acceptance or shutil.which('php'),'Exact REST mode requires PHP CLI')
    with tempfile.TemporaryDirectory(prefix='at4750-') as tmp,contextlib.ExitStack() as stack:
        root=Path(tmp).resolve();os.chmod(root,0o700)
        env=private_env(root)
        ports=free_ports() if acceptance else (9,10)
        dev=make_instance(source,root,'dev',env,acceptance,ports[0])
        deployment=make_instance(source,root,'dep',env,acceptance,ports[1])
        fixture=workflow(dev,deployment,root,env)
        if not supports_unix():
            with env_scope(env):
                clients=(registry_client(dev),registry_client(deployment))
                results=check_workers(dev,deployment,clients,fixture,env)
            return {'scope':'actual reviewed Registry/Manager instances (no Unix sockets/PHP transport)',
                    'results':results,'rest_acceptance':'NOT RUN'}
        clients=tuple(start_worker(stack,i,env,root) for i in (dev,deployment))
        if not acceptance:
            return {'scope':'actual independent temporary worker processes / Unix sockets (not REST)',
                    'results':check_workers(dev,deployment,clients,fixture,env),'rest_acceptance':'NOT RUN'}
        for i in (dev,deployment):start_http(stack,i,env,root)
        return {'scope':'exact catalog tests via independent loopback PHP/diagnostic/worker processes',
                'results':exact_cases(dev,deployment,fixture,env,selected),
                'real_dev_or_live':'NOT ACCESSED'}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--bridge-source',required=True,type=Path)
    mode=parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--self-test',action='store_true')
    mode.add_argument('--acceptance',action='store_true')
    parser.add_argument('--case',choices=(*CASES,'both'),default='both')
    args=parser.parse_args()
    require(os.geteuid()!=0,'Run only as an ordinary non-root operator')
    source=args.bridge_source.resolve(strict=True)
    require(source.is_dir(),'Reviewed Bridge source directory required')
    selected=CASES if args.case=='both' else (args.case,)
    print(json.dumps(run(source,args.acceptance,selected),indent=2))


if __name__=='__main__':main()
