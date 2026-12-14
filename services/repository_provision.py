"""Create or clone a GitHub repository, its deploy key, and local registration."""
import json
import os
from pathlib import Path
import re
import shlex
import stat
import subprocess
import urllib.error
import urllib.request


def validate(data):
    cloning = data.get('action') == 'clone_repository'
    allowed = {'action', 'environment', 'project', 'owner', 'name'}
    if not cloning:
        allowed.update({'private', 'description'})
    if set(data) - allowed:
        raise ValueError('Unknown repository creation parameter')
    if not isinstance(data.get('name'), str) or not re.fullmatch(r'[a-z0-9][a-z0-9_-]{0,99}', data['name']):
        raise ValueError('name must be a lowercase repository name, not a path')
    if not isinstance(data.get('owner'), str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9-]{0,38}', data['owner']):
        raise ValueError('owner must be the authenticated GitHub account login')
    if not isinstance(data.get('private', True), bool):
        raise ValueError('private must be a boolean (default true)')
    if not isinstance(data.get('description', ''), str) or len(data.get('description', '')) > 350:
        raise ValueError('description must contain at most 350 characters')


class GitHub:
    def __init__(self, path):
        # Read only a protected regular file; never accept credentials in API JSON.
        fd = os.open(str(path), os.O_RDONLY | os.O_NOFOLLOW)
        with os.fdopen(fd) as stream:
            info = os.fstat(stream.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_mode & 0o077:
                raise ValueError('GitHub credential must be a private regular file (mode 600)')
            self.token = stream.read(4096).strip()
        if not self.token or any(c.isspace() for c in self.token):
            raise ValueError('Invalid GitHub credential file')

    def request(self, method, path, body=None):
        request = urllib.request.Request('https://api.github.com' + path,
            data=None if body is None else json.dumps(body).encode(), method=method,
            headers={'Accept': 'application/vnd.github+json', 'Authorization': 'Bearer ' + self.token,
                     'Content-Type': 'application/json', 'User-Agent': 'Blacksheep-Bridge',
                     'X-GitHub-Api-Version': '2022-11-28'})
        try:
            # Refuse redirects rather than forwarding credentials to another host.
            class NoRedirect(urllib.request.HTTPRedirectHandler):
                def redirect_request(self, *args, **kwargs):
                    return None
            with urllib.request.build_opener(NoRedirect()).open(request, timeout=30) as reply:
                return json.load(reply)
        except urllib.error.HTTPError as error:
            # Provider bodies can echo request fields; keep credentials/body out of jobs.
            raise RuntimeError('GitHub {} {} returned HTTP {}'.format(method, path, error.code)) from None
        except urllib.error.URLError:
            raise RuntimeError('GitHub connection failed') from None


def provision(config_path, data, checkpoint):
    validate(data)
    config_path = Path(config_path)
    if config_path.is_symlink():
        raise ValueError('Configuration symlinks are not allowed')
    config = json.loads(config_path.read_text())
    root = Path(config['project_root'])
    application = Path(config['application_root'])
    if root.is_symlink() or root.resolve() != application.resolve().parent or config_path.resolve() != application.resolve() / 'var/config/instance.json':
        raise ValueError('Repository root must belong to this Bridge instance')
    cloning = data.get('action') == 'clone_repository'
    owner, name = data['owner'], data['name']
    target = root / name
    if target.exists() or target.is_symlink() or name in config['projects']:
        raise ValueError('Project already exists locally; no changes made')
    secrets = Path(config['secrets_root']) / 'blacksheep-bridge'
    try:
        github = GitHub(secrets / 'github-token')
    except FileNotFoundError:
        raise ValueError('GitHub setup required: save the account credential in the protected Bridge github-token file') from None
    known_hosts = Path.home() / '.ssh/github-verified-ed25519'
    if known_hosts.is_symlink() or not known_hosts.is_file():
        raise ValueError('Verified GitHub known-hosts file is required before provisioning')
    account = github.request('GET', '/user')
    if account.get('login', '').lower() != owner.lower():
        raise ValueError('owner does not match the authorized GitHub account')
    owner = account['login']
    key_dir = secrets / 'repository-keys'
    if key_dir.is_symlink():
        raise ValueError('Deploy-key directory must not be a symlink')
    key_dir.mkdir(mode=0o700, exist_ok=True)
    # Keep environment-specific clone keys separate when instances share secrets.
    suffix = '--' + config['environment'] + '--clone' if cloning else ''
    key = key_dir / (owner + '--' + name + suffix)
    if key.exists() or Path(str(key) + '.pub').exists() or key.is_symlink() or Path(str(key) + '.pub').is_symlink():
        raise ValueError('Deploy-key path already exists; inspect the earlier job before retrying')
    full_name = owner + '/' + name
    if cloning:
        repo = github.request('GET', '/repos/' + full_name)
        if repo.get('full_name', '').lower() != full_name.lower():
            raise RuntimeError('GitHub returned an unexpected repository identity')
        if not repo.get('permissions', {}).get('admin'):
            raise ValueError('Repository admin permission is required to provision its deploy key')
        checkpoint(repository_verified=True, repository_url='https://github.com/' + full_name)
    subprocess.run(['ssh-keygen', '-q', '-t', 'ed25519', '-N', '', '-C', 'Bridge ' + name,
                    '-f', str(key)], check=True, timeout=30, stdin=subprocess.DEVNULL,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    key.chmod(0o600)
    checkpoint(deploy_key_generated=True)
    if not cloning:
        repo = github.request('POST', '/user/repos', {'name': name, 'private': data.get('private', True),
                                'description': data.get('description', ''), 'auto_init': True})
        if repo.get('full_name', '').lower() != full_name.lower():
            raise RuntimeError('GitHub returned an unexpected repository identity')
        checkpoint(repository_created=True, repository_url='https://github.com/' + full_name)
    github.request('POST', '/repos/' + full_name + '/keys',
                   {'title': 'Bridge ' + config['environment'], 'key': Path(str(key) + '.pub').read_text().strip(), 'read_only': cloning and config.get('profile') == 'deployment'})
    checkpoint(deploy_key_added=True)
    ssh = 'ssh -F /dev/null -i {} -o IdentityAgent=none -o IdentitiesOnly=yes -o BatchMode=yes -o StrictHostKeyChecking=yes -o HostKeyAlgorithms=ssh-ed25519 -o UserKnownHostsFile={} -o GlobalKnownHostsFile=/dev/null'.format(shlex.quote(str(key)), shlex.quote(str(known_hosts)))
    env = dict(os.environ, GIT_SSH_COMMAND=ssh, GIT_TERMINAL_PROMPT='0', GIT_CONFIG_NOSYSTEM='1')
    origin = 'git@github.com:' + full_name + '.git'
    target.mkdir(mode=0o755)  # Exclusive reservation; never replace an existing checkout.
    def git(*args):
        result = subprocess.run(['git', '-c', 'core.hooksPath=/dev/null', *args], env=env,
            check=False, timeout=120, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, universal_newlines=True)
        if result.returncode:
            raise RuntimeError('Repository Git operation failed; existing repository and key preserved for inspection')
        return result.stdout.strip()
    git('clone', '--', origin, str(target))
    checkpoint(repository_cloned=True)
    git('-C', str(target), 'config', 'core.sshCommand', ssh)
    git('-C', str(target), 'rev-parse', '--verify', 'HEAD')
    branch = git('-C', str(target), 'symbolic-ref', '--short', 'HEAD')
    if git('-C', str(target), 'rev-parse', '--show-toplevel') != str(target):
        raise RuntimeError('Clone did not create an independent repository')
    latest = json.loads(config_path.read_text())
    if name in latest['projects']:
        raise RuntimeError('Registration changed during provisioning; inspect before retrying')
    latest['projects'][name] = {'repository': str(target), 'origin': origin, 'branch': branch, 'test_commands': []}
    info = config_path.stat()
    temp = config_path.with_suffix('.provision-tmp')
    with temp.open('x') as stream:
        json.dump(latest, stream, indent=2)
    temp.chmod(stat.S_IMODE(info.st_mode))
    os.chown(str(temp), info.st_uid, info.st_gid)
    temp.replace(config_path)
    checkpoint(project_created=name, branch=branch, repository_registered=True)
    return latest
