#!/usr/bin/env python3
"""Attach Bridge routes to the existing, enabled DEV TLS vhost."""
import argparse
import json
from pathlib import Path
import re

HOST = 'dev.bridge.blacksheep-node-c04fe.com'
START = '# BEGIN BRIDGE DEV OAUTH ROUTES'
END = '# END BRIDGE DEV OAUTH ROUTES'


def plan(available, enabled, host, source, secrets):
    if host != HOST:
        raise ValueError('TLS integration is restricted to the exact DEV hostname')
    for path in (source, secrets):
        if not re.fullmatch(r'/[A-Za-z0-9_/-]+', str(path)):
            raise ValueError('Invalid source or secrets path')
    matches = []
    roots = {Path(available).resolve(), (Path(available).parent / 'conf-available').resolve(), Path(enabled).resolve()}
    seen = set()
    for active in Path(enabled).glob('*.conf'):
        if not active.exists():
            continue
        p = active.resolve(strict=True)
        if p.parent not in roots or not p.is_file() or p in seen:
            continue
        seen.add(p)
        text = p.read_text()
        for m in re.finditer(r'<VirtualHost\b([^>]*)>.*?</VirtualHost\s*>', text, re.S | re.I):
            block = m.group()
            if not any(x.endswith(':443') for x in m.group(1).split()):
                continue
            names = re.findall(r'^\s*ServerName\s+([^\s#]+)', block, re.M | re.I)
            if names == [host]:
                matches.append((p, text, m))
    if len(matches) != 1:
        raise ValueError('Expected exactly one enabled DEV TLS vhost; found ' + str(len(matches)))
    p, text, m = matches[0]
    block = m.group()
    if (START in block) != (END in block):
        raise ValueError('Incomplete managed TLS route block')
    block = re.sub(r'\n[ \t]*' + re.escape(START) + r'.*?' + re.escape(END) + r'\n?', '\n', block, flags=re.S)
    routes = {
        '/mcp': 'mcp.php',
        '/oauth/authorize': 'oauth-authorize.php',
        '/oauth/token': 'oauth-token.php',
        '/.well-known/oauth-authorization-server': 'oauth-metadata.php',
        '/.well-known/oauth-protected-resource': 'oauth-protected-resource-metadata.php',
        '/.well-known/oauth-protected-resource/mcp': 'oauth-protected-resource-metadata.php',
        '/.well-known/oauth-protected-resource/mcp.php': 'oauth-protected-resource-metadata.php',
    }
    # Existing unowned aliases can shadow managed routes. Stop for review.
    for route in routes:
        for line in block.splitlines():
            if re.match(r'^\s*Alias(?:Match)?\s', line, re.I) and route in line:
                raise ValueError('Existing TLS alias needs reconciliation: ' + route)
    lines = [START]
    for route, filename in routes.items():
        lines.append('AliasMatch "^' + re.escape(route) + '$" "' + str(source) + '/public/' + filename + '"')
    lines += ['<Directory "' + str(source) + '/public">',
              '    SetEnv BLACKSHEEP_SECRETS_ROOT "' + str(secrets) + '"',
              '    SetEnv BRIDGE_OAUTH_ISSUER "https://' + host + '"',
              '    Require all granted', '    Options -Indexes', '    AllowOverride None', '</Directory>', END]
    block = re.sub(r'\s*</VirtualHost\s*>', lambda _: '\n' + '\n'.join(lines) + '\n</VirtualHost>', block, count=1, flags=re.I)
    return p, text, text[:m.start()] + block + text[m.end():]


def apply_plan(target, old, new, backup):
    backup = Path(backup)
    marker = backup / 'tls-target.json'
    if marker.exists():
        raise ValueError('TLS backup already exists')
    if target.is_symlink() or target.read_text() != old:
        raise ValueError('TLS configuration changed after preflight')
    (backup / 'tls-original.conf').write_text(old)
    marker.write_text(json.dumps({'path': str(target)}))
    target.write_text(new)


def restore_backup(backup, allowed_root=Path('/etc/apache2/sites-available'), allowed_enabled=None):
    backup = Path(backup)
    marker = backup / 'tls-target.json'
    if marker.exists():
        target = Path(json.loads(marker.read_text())['path'])
        enabled = Path(allowed_enabled) if allowed_enabled is not None else allowed_root.parent / 'sites-enabled'
        roots = {allowed_root.resolve(), (allowed_root.parent / 'conf-available').resolve(), enabled.resolve()}
        if target.is_symlink() or target.parent.resolve() not in roots:
            raise ValueError('Unexpected TLS restore target')
        target.write_bytes((backup / 'tls-original.conf').read_bytes())


def main():
    a = argparse.ArgumentParser()
    a.add_argument('--mode', choices=['check', 'apply', 'restore'], required=True)
    a.add_argument('--host', default=HOST)
    a.add_argument('--source', required=True)
    a.add_argument('--secrets', required=True)
    a.add_argument('--backup', required=True)
    args = a.parse_args()
    backup = Path(args.backup)
    if args.mode == 'restore':
        restore_backup(backup)
        return
    target, old, new = plan('/etc/apache2/sites-available', '/etc/apache2/sites-enabled', args.host, args.source, args.secrets)
    if args.mode == 'apply':
        apply_plan(target, old, new, backup)
    print('DEV TLS routes ' + ('validated' if args.mode == 'check' else 'updated'))


if __name__ == '__main__':
    main()
