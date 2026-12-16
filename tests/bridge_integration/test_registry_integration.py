import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import socket
import time
import io
import types
import unittest

BASE = Path(__file__).resolve().parent
APP = Path(os.environ.get('BRIDGE_TEST_SOURCE_ROOT', str(BASE.parents[1]))).resolve()
sys.path.insert(0, str(APP / 'services'))
from deploy_manager import Registry, Handler


class BootstrapRegistryIntegration(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.repo = self.root / 'blacksheep-bridge'
        self.repo.mkdir()
        shutil.copytree(APP / 'services', self.repo / 'services', ignore=shutil.ignore_patterns('__pycache__'))
        shutil.copy(APP / 'install-bridge.sh', self.repo)
        for args in [('init', '-q'), ('add', '.'), ('-c', 'user.name=Test', '-c', 'user.email=test@example.invalid', 'commit', '-qm', 'fixture'), ('remote', 'add', 'origin', 'https://example.invalid/bridge.git')]:
            subprocess.run(['git', '-C', str(self.repo), *args], check=True, capture_output=True)
        with (self.repo / '.git/info/exclude').open('a') as f:
            f.write('\nvar/\n')
        (self.repo / 'var/config').mkdir(parents=True)
        (self.repo / 'var/backups').mkdir()
        script = (APP / 'install-deploy.sh').read_text()
        self.code = script.split("<<'PY'\n", 1)[1].split('\nPY', 1)[0]

    def bootstrap(self, profile='authoring', url='https://dev.bridge.example.com/'):
        return subprocess.run(['python3', '-c', self.code, str(self.repo), 'dev', url, profile], capture_output=True, text=True, env={**os.environ, 'BLACKSHEEP_SECRETS_ROOT': str(self.root / 'secrets'), 'PYTHONDONTWRITEBYTECODE': '1'})

    def registry(self, profile='authoring'):
        r = self.bootstrap(profile)
        self.assertEqual(r.returncode, 0, r.stderr)
        cfg = json.loads((self.repo / 'var/config/instance.json').read_text())
        return Registry(cfg, self.root / 'jobs')

    def test_https_bootstrap_discovery(self):
        r = self.registry().request({'action': 'projects'})
        self.assertEqual(r['environment'], 'dev')
        self.assertEqual(r['projects'][0]['environments'], ['dev'])

    def test_cross_environment_rejected(self):
        with self.assertRaises(ValueError):
            self.registry().request({'action': 'projects', 'environment': 'live'})

    def test_deployment_write_rejected(self):
        with self.assertRaises(ValueError):
            self.registry('deployment').request({'action': 'write', 'path': 'probe.txt', 'content': 'x', 'create': True})
        self.assertFalse((self.root / 'probe.txt').exists())

    def test_authoring_write_read_and_stale_version(self):
        reg = self.registry()
        req = {'project': 'blacksheep-bridge', 'path': 'probe.txt'}
        reg.request(dict(req, action='write', content='one', create=True))
        first = reg.request(dict(req, action='read'))
        reg.request(dict(req, action='write', content='two', expected_sha256=first['sha256']))
        with self.assertRaises(ValueError):
            reg.request(dict(req, action='write', content='stale', expected_sha256=first['sha256']))
        self.assertEqual((self.repo / 'probe.txt').read_text(), 'two')

    def test_path_escape_rejected(self):
        reg = self.registry()
        with self.assertRaises(ValueError):
            reg.request({'action': 'read', 'project': 'blacksheep-bridge', 'path': '../outside'})

    def test_secret_path_rejected(self):
        reg = self.registry()
        with self.assertRaises(ValueError):
            reg.request({'action': 'read', 'project': 'blacksheep-bridge', 'path': '.env'})

    def test_symlink_read_rejected(self):
        reg = self.registry()
        outside = self.root / 'outside'
        outside.write_text('private')
        (self.repo / 'link').symlink_to(outside)
        with self.assertRaises((ValueError, OSError)):
            reg.request({'action': 'read', 'project': 'blacksheep-bridge', 'path': 'link'})

    def test_dirty_checkout_rejected(self):
        (self.repo / 'uncommitted').write_text('x')
        r = self.bootstrap()
        self.assertNotEqual(r.returncode, 0)
        self.assertIn('Uncommitted', r.stderr)
        self.assertFalse((self.repo / 'var/config/instance.json').exists())

    def test_invalid_url_preserves_config(self):
        self.registry()
        p = self.repo / 'var/config/instance.json'
        before = p.read_bytes()
        r = self.bootstrap(url='https://user:pass@dev.bridge.example.com/')
        self.assertNotEqual(r.returncode, 0)
        self.assertEqual(p.read_bytes(), before)


class WorkerSocketIntegration(BootstrapRegistryIntegration):
    def worker(self, profile='authoring'):
        try:
            probe = socket.socket(socket.AF_UNIX)
            probe.close()
        except PermissionError:
            self.skipTest('Environment prohibits Unix sockets; run on DEV')
        r = self.bootstrap(profile)
        self.assertEqual(r.returncode, 0, r.stderr)
        (self.repo / 'var/run/deploy').mkdir(parents=True)
        log = tempfile.TemporaryFile()
        self.addCleanup(log.close)
        proc = subprocess.Popen(['python3', str(self.repo / 'services/deploy_manager.py'), '--config', str(self.repo / 'var/config/instance.json')], stdout=log, stderr=log)
        def stop():
            if proc.poll() is None:
                proc.terminate()
            proc.wait(timeout=5)
        self.addCleanup(stop)
        self.sock = self.repo / 'var/run/deploy/deploy.sock'
        for _ in range(100):
            if self.sock.exists():
                return proc
            if proc.poll() is not None:
                log.seek(0)
                self.fail(log.read().decode())
            time.sleep(.01)
        self.fail('Worker socket did not appear')

    def call(self, data=None, raw=None):
        with socket.socket(socket.AF_UNIX) as s:
            s.settimeout(3)
            s.connect(str(self.sock))
            s.sendall(raw if raw is not None else json.dumps(data).encode() + b'\n')
            return json.loads(s.makefile('rb').readline())

    def test_worker_discovery_and_isolation(self):
        self.worker()
        self.assertTrue(self.call({'action': 'projects'})['ok'])
        rejected = self.call({'action': 'projects', 'environment': 'live'})
        self.assertFalse(rejected['ok'])
        self.assertIn('only environment=dev', rejected['error'])

    def test_worker_malformed_request_recovers(self):
        self.worker()
        self.assertFalse(self.call(raw=b'not-json\n')['ok'])
        self.assertFalse(self.call(raw=b'[]\n')['ok'])
        self.assertTrue(self.call({'action': 'projects'})['ok'])

    def test_worker_deployment_rejects_writes(self):
        self.worker('deployment')
        reply = self.call({'action': 'write', 'project': 'blacksheep-bridge', 'path': 'probe.txt', 'content': 'x', 'create': True})
        self.assertFalse(reply['ok'])
        self.assertFalse((self.repo / 'probe.txt').exists())

    def test_worker_authoring_round_trip(self):
        self.worker()
        req = {'project': 'blacksheep-bridge', 'path': 'probe.txt'}
        self.assertTrue(self.call(dict(req, action='write', content='one', create=True))['ok'])
        version = self.call(dict(req, action='read'))['sha256']
        self.assertTrue(self.call(dict(req, action='write', content='two', expected_sha256=version))['ok'])
        self.assertFalse(self.call(dict(req, action='write', content='stale', expected_sha256=version))['ok'])
        self.assertEqual((self.repo / 'probe.txt').read_text(), 'two')

    def test_worker_unknown_project_rejected(self):
        self.worker()
        reply = self.call({'action': 'read', 'project': 'unregistered', 'path': 'probe.txt'})
        self.assertFalse(reply['ok'])
        self.assertIn('Unknown project', reply['error'])


class HandlerIntegration(BootstrapRegistryIntegration):
    def handler(self, payload, profile='authoring'):
        reg = self.registry(profile)
        class Connection:
            def __init__(self):
                self.input = io.BytesIO(payload)
                self.output = bytearray()
            def settimeout(self, value):
                pass
            def makefile(self, mode, buffering=-1):
                return self.input
            def sendall(self, value):
                self.output.extend(value)
        conn = Connection()
        Handler(conn, None, types.SimpleNamespace(manager=reg))
        return json.loads(conn.output)

    def test_handler_discovery(self):
        reply = self.handler(b'{"action":"projects"}\n')
        self.assertTrue(reply['ok'])
        self.assertEqual(reply['environment'], 'dev')
        self.assertEqual(reply['trace'][-1]['ok'], True)

    def test_handler_invalid_json(self):
        reply = self.handler(b'invalid\n')
        self.assertFalse(reply['ok'])

    def test_handler_requires_object(self):
        reply = self.handler(b'[]\n')
        self.assertFalse(reply['ok'])
        self.assertIn('Expected object', reply['error'])

    def test_handler_requires_newline(self):
        reply = self.handler(b'{"action":"projects"}')
        self.assertFalse(reply['ok'])
        self.assertIn('Invalid request size', reply['error'])

    def test_handler_cross_environment(self):
        reply = self.handler(b'{"action":"projects","environment":"live"}\n')
        self.assertFalse(reply['ok'])

    def test_handler_deployment_write(self):
        reply = self.handler(b'{"action":"write","path":"probe.txt","content":"x","create":true}\n', 'deployment')
        self.assertFalse(reply['ok'])
        self.assertFalse((self.root / 'probe.txt').exists())


def load_tests(loader, tests, pattern):
    suite = unittest.TestSuite()
    suite.addTests(loader.loadTestsFromTestCase(BootstrapRegistryIntegration))
    for cls in (WorkerSocketIntegration, HandlerIntegration):
        for name in cls.__dict__:
            if name.startswith('test_'):
                suite.addTest(cls(name))
    return suite


if __name__ == '__main__':
    unittest.main(verbosity=2)
