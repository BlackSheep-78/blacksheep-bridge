import json
import os
import unittest
from unittest.mock import patch
from testing.fixture_preflight import validate, REQUIRED_FAILURES

LIVE='https://live.example.invalid'
def fixture_env():
    env={
        'BRIDGE_TEST_ALLOW_FIXTURES':'1',
        'BRIDGE_TEST_ISOLATION':json.dumps({'project':'acceptance-fixture-one','other_project':'acceptance-fixture-two','peer':{'url':'https://peer.example.invalid'}}),
        'BRIDGE_TEST_FAILURE_ENDPOINTS':json.dumps({name:{'url':'https://'+name.replace('_','-')+'.example.invalid'} for name in REQUIRED_FAILURES}),
        'BRIDGE_TEST_WORKFLOW':json.dumps({'project':'acceptance-fixture-workflow','secret_canary':'unique-test-canary-123',
             'dev':{'url':'https://workflow-dev.example.invalid','token_env':'BRIDGE_TEST_DEV_TOKEN'},
             'deployment':{'url':'https://workflow-deploy.example.invalid','token_env':'BRIDGE_TEST_DEPLOY_TOKEN'}}),
        'BRIDGE_TEST_DEV_TOKEN':'disposable-dev-token',
        'BRIDGE_TEST_DEPLOY_TOKEN':'disposable-deploy-token',
    }
    return env

class FixturePreflightTests(unittest.TestCase):
    def test_valid_metadata(self):
        with patch.dict(os.environ,fixture_env(),clear=True):
            result=validate('dev',LIVE)
        self.assertEqual(result['failure_scenarios'],10)
        self.assertEqual(result['endpoints_checked'],13)
    def test_rejects_live_and_missing_config(self):
        env=fixture_env()
        with patch.dict(os.environ,env,clear=True):
            with self.assertRaisesRegex(ValueError,'DEV only'):validate('live',LIVE)
        del env['BRIDGE_TEST_FAILURE_ENDPOINTS']
        with patch.dict(os.environ,env,clear=True):
            with self.assertRaisesRegex(ValueError,'missing'):validate('dev',LIVE)
    def test_rejects_live_endpoint(self):
        env=fixture_env()
        workflow=json.loads(env['BRIDGE_TEST_WORKFLOW'])
        workflow['dev']['url']=LIVE
        env['BRIDGE_TEST_WORKFLOW']=json.dumps(workflow)
        with patch.dict(os.environ,env,clear=True):
            with self.assertRaisesRegex(ValueError,'LIVE endpoint'):validate('dev',LIVE)
    def test_rejects_duplicate_endpoint(self):
        env=fixture_env()
        workflow=json.loads(env['BRIDGE_TEST_WORKFLOW'])
        workflow['deployment']['url']=workflow['dev']['url']
        env['BRIDGE_TEST_WORKFLOW']=json.dumps(workflow)
        with patch.dict(os.environ,env,clear=True):
            with self.assertRaisesRegex(ValueError,'distinct'):validate('dev',LIVE)

if __name__=='__main__':unittest.main()
