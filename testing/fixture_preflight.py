#!/usr/bin/env python3
"""Validate disposable DEV acceptance fixture metadata without contacting endpoints."""
import json
import os
import re
from urllib.parse import urlsplit

REQUIRED_FAILURES = frozenset((
    'missing_config','invalid_config','missing_token','missing_management_token',
    'diagnostic_unavailable','management_unavailable','diagnostic_timeout',
    'management_timeout','malformed_diagnostic','malformed_management',
))
VARS = ('BRIDGE_TEST_ISOLATION','BRIDGE_TEST_FAILURE_ENDPOINTS','BRIDGE_TEST_WORKFLOW')


def endpoint(config, label, production_url):
    if not isinstance(config, dict):
        raise ValueError(label + ': endpoint configuration must be an object')
    url = config.get('url')
    if not isinstance(url, str):
        raise ValueError(label + ': URL missing')
    parsed = urlsplit(url)
    if parsed.scheme not in ('http','https') or not parsed.netloc or parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise ValueError(label + ': invalid endpoint URL')
    if url.rstrip('/') == production_url.rstrip('/'):
        raise ValueError(label + ': LIVE endpoint forbidden')
    return url.rstrip('/')


def validate(environment, production_url):
    if environment != 'dev':
        raise ValueError('Fixture preflight is DEV only')
    if not production_url:
        raise ValueError('LIVE endpoint URL required for exclusion check')
    if os.environ.get('BRIDGE_TEST_ALLOW_FIXTURES') != '1':
        raise ValueError('Fixture authorization flag not enabled')
    values = {}
    for key in VARS:
        raw = os.environ.get(key)
        if not raw:
            raise ValueError(key + ': fixture configuration missing')
        try:
            values[key] = json.loads(raw)
        except ValueError:
            raise ValueError(key + ': invalid JSON') from None
    isolation = values[VARS[0]]
    if not isinstance(isolation, dict):
        raise ValueError('Isolation fixture must be an object')
    names = (isolation.get('project'),isolation.get('other_project'))
    if len(set(names)) != 2 or not all(isinstance(n,str) and re.fullmatch(r'acceptance-fixture-[a-z0-9-]+',n) for n in names):
        raise ValueError('Two distinct disposable isolation projects required')
    urls = {endpoint(isolation.get('peer'),'isolation peer',production_url)}
    failures = values[VARS[1]]
    if not isinstance(failures,dict) or set(failures) != REQUIRED_FAILURES:
        raise ValueError('Exactly ten failure scenarios required')
    for name,config in failures.items():
        url = endpoint(config,name,production_url)
        if url in urls:
            raise ValueError('Fixture endpoints must be distinct')
        urls.add(url)
    workflow = values[VARS[2]]
    if not isinstance(workflow,dict) or not isinstance(workflow.get('project'),str) or not re.fullmatch(r'acceptance-fixture-[a-z0-9-]+',workflow['project']):
        raise ValueError('Disposable workflow project required')
    if not isinstance(workflow.get('secret_canary'),str) or len(workflow['secret_canary']) < 12:
        raise ValueError('Workflow secret canary required')
    for role in ('dev','deployment'):
        config = workflow.get(role)
        url = endpoint(config,'workflow '+role,production_url)
        if url in urls:
            raise ValueError('Fixture endpoints must be distinct')
        urls.add(url)
        token_env = config.get('token_env')
        if not isinstance(token_env,str) or not re.fullmatch(r'BRIDGE_TEST_[A-Z0-9_]+',token_env) or not os.environ.get(token_env):
            raise ValueError('Workflow runtime token missing')
    return {'environment':'dev','isolation_projects':2,'failure_scenarios':10,'workflow_roles':2,'endpoints_checked':len(urls),'ready_for_connectivity_check':True}


if __name__ == '__main__':
    import argparse
    parser=argparse.ArgumentParser()
    parser.add_argument('--environment',choices=['dev'],required=True)
    parser.add_argument('--live-url',required=True)
    args=parser.parse_args()
    print(json.dumps(validate(args.environment,args.live_url)))
