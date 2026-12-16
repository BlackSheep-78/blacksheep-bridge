"""AT-API-0048 — Recovery and concurrency."""
import run_legacy
import test_playbook
from run_legacy import *
from test_playbook import *

class Test(run_legacy.Acceptance):
    def test_AT_API_0048_recovery_and_concurrency(self):
        status, discovery = self.request()
        self.assertEqual(status, 200)
        self.assertIs(discovery.get('ok'), True)
        source = Path(__file__).resolve().parents[1] / 'services' / 'deploy_manager.py'
        self.assertTrue(source.is_file(), 'Run isolated worker fixture from the complete repository checkout')
        spec = importlib.util.spec_from_file_location('bridge_acceptance_worker', source)
        worker = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(worker)
        entered, release = (threading.Event(), threading.Event())
        head = 'a' * 40
    
        class FixtureManager(worker.Manager):
    
            def validate_at(self, repo, clean=True):
                pass
    
            def git(self, *args):
                return head if args == ('rev-parse', 'HEAD') else ''
    
            def execute_installer(self, job, repo):
                entered.set()
                if not release.wait(5):
                    raise RuntimeError('Fixture release timed out')
                raise RuntimeError('Fixture installer interrupted')
        with tempfile.TemporaryDirectory(prefix='bridge-acceptance-recovery-') as temporary:
            root = Path(temporary)
            repo = root / 'acceptance-fixture-worker'
            repo.mkdir()
            config = {'repository': str(repo), 'environment': 'dev', 'project': repo.name, 'permissions': ['install', 'pull', 'status'], 'test_commands': [], 'installer': 'fixture-installer.sh'}
            state = root / 'state'
            first = FixtureManager(config, state)
            second = FixtureManager(config, state)
    
            def terminal(manager, job_id):
                deadline = time.monotonic() + 5
                while time.monotonic() < deadline:
                    job = manager.request({'action': 'status', 'job_id': job_id})['job']
                    if job['state'] in ('succeeded', 'failed', 'interrupted'):
                        return job
                    time.sleep(0.01)
                self.fail('Isolated worker fixture did not finish')
            submitted = first.request({'action': 'install', 'commit': head})
            try:
                self.assertTrue(entered.wait(5), 'Fixture installer did not start')
                with self.assertRaisesRegex(ValueError, 'Another deployment job'):
                    first.request({'action': 'pull'})
                competing = second.request({'action': 'pull'})
                rejected = terminal(second, competing['job_id'])
                self.assertEqual(rejected['state'], 'failed')
                self.assertTrue(rejected.get('error'))
                self.assertNotIn('commit', rejected)
            finally:
                release.set()
            interrupted = terminal(first, submitted['job_id'])
            self.assertEqual(interrupted['state'], 'failed')
            self.assertIn('Fixture installer interrupted', interrupted.get('error', ''))
            self.assertNotEqual(interrupted.get('health_check'), 'passed')
            self.assertIsNone(first.active)
            for record in state.glob('*.json'):
                self.assertIsInstance(json.loads(record.read_text()), dict)
            seeded = []
            for value in ('queued', 'running', 'succeeded'):
                job_id = uuid.uuid4().hex
                first.save({'job_id': job_id, 'project': repo.name, 'action': 'install', 'state': value})
                seeded.append((job_id, value))
            restarted = worker.Manager(config, state)
            for job_id, original in seeded:
                job = restarted.request({'action': 'status', 'job_id': job_id})['job']
                self.assertEqual(job['state'], 'succeeded' if original == 'succeeded' else 'interrupted')
                if original != 'succeeded':
                    self.assertIn('restarted', job.get('error', ''))
                    self.assertNotEqual(job.get('health_check'), 'passed')
            self.assertEqual(len(list(state.glob('*.json'))), 5)
            self.assertFalse(list(state.glob('*.tmp')), 'Incomplete job publication remained')
