"""AT-API-0040 — Commit conflicts."""
import run_legacy
import test_playbook
from run_legacy import *
from test_playbook import *

class Test(run_legacy.Acceptance):
    def test_AT_API_0040_commit_conflicts(self):
        status, discovery = self.request()
        self.assertEqual(status, 200)
        self.assertIs(discovery.get('ok'), True)
        source = Path(__file__).resolve().parents[3] / 'services' / 'deploy_manager.py'
        spec = importlib.util.spec_from_file_location('bridge_acceptance_commit_worker', source)
        worker = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(worker)
        case = self
    
        class FixtureManager(worker.Manager):
            scenario = ''
    
            def git_at(self, repo, *args):
                process = subprocess.Popen(['git', '--literal-pathspecs', '-c', 'core.hooksPath=/dev/null', '-c', 'commit.gpgsign=false', '-C', str(repo), *args], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env={**os.environ, 'GIT_TERMINAL_PROMPT': '0'})
                stdout, stderr = process.communicate(timeout=10)
                case.assertEqual(process.returncode, 0, 'Disposable Git fixture command failed: ' + stderr)
                return stdout.strip()
    
            def git(self, *args):
                case.assertNotIn('commit', args, 'Conflict protection attempted a commit')
                if args[:2] == ('add', '--') or args[:3] == ('add', '-f', '--'):
                    if self.scenario == 'staging_race':
                        (self.repo / 'selected.txt').write_text('changed during staging\n')
                    elif self.scenario == 'unexpected_staging':
                        self.git_at(self.repo, 'add', '--', 'unrelated.txt')
                return self.git_at(self.repo, *args)
        cases = {'stale_head': 'review is stale', 'stale_snapshot': 'review is stale', 'prior_staging': 'Other staged files', 'unexpected_staging': 'Unexpected staged paths', 'staging_race': 'Files changed while staging'}
        for scenario, error in cases.items():
            with self.subTest(scenario=scenario), tempfile.TemporaryDirectory(prefix='bridge-acceptance-commit-') as temporary:
                repo = Path(temporary) / 'acceptance-fixture-commit'
                repo.mkdir()
                config = {'repository': str(repo), 'environment': 'dev', 'permissions': ['commit', 'status'], 'origin': str(Path(temporary) / 'origin.git'), 'branch': 'main'}
                manager = FixtureManager(config, Path(temporary) / 'state')
                manager.git_at(repo, 'init')
                manager.git_at(repo, 'symbolic-ref', 'HEAD', 'refs/heads/main')
                manager.git_at(repo, 'remote', 'add', 'origin', config['origin'])
                manager.git_at(repo, 'config', 'user.name', 'Acceptance Fixture')
                manager.git_at(repo, 'config', 'user.email', 'acceptance@example.invalid')
                for name in ('selected.txt', 'unrelated.txt'):
                    (repo / name).write_text('initial\n')
                manager.git_at(repo, 'add', '--', 'selected.txt', 'unrelated.txt')
                manager.git_at(repo, 'commit', '-m', 'Disposable fixture baseline')
                before_head = manager.git_at(repo, 'rev-parse', 'HEAD')
                (repo / 'selected.txt').write_text('reviewed selection\n')
                (repo / 'unrelated.txt').write_text('unrelated work must survive\n')
                if scenario == 'prior_staging':
                    manager.git_at(repo, 'add', '--', 'unrelated.txt')
                staged_before = manager.git_at(repo, 'ls-files', '--stage', '--', 'unrelated.txt')
                review = manager.snapshot(['selected.txt'])
                request = {'paths': ['selected.txt'], 'expected_head': review['head'], 'expected_snapshot': review['snapshot'], 'message': 'must be refused', 'author': {'name': 'Acceptance Fixture', 'email': 'acceptance@example.invalid'}}
                if scenario == 'stale_head':
                    request['expected_head'] = '0' * 40
                if scenario == 'stale_snapshot':
                    request['expected_snapshot'] = '0' * 64
                manager.scenario = scenario
                job = {'parameters': request}
                with self.assertRaisesRegex(ValueError, error):
                    manager.commit_files(job)
                self.assertNotIn('commit', job)
                self.assertEqual(manager.git_at(repo, 'rev-parse', 'HEAD'), before_head)
                self.assertEqual((repo / 'unrelated.txt').read_text(), 'unrelated work must survive\n')
                expected_selected = 'changed during staging\n' if scenario == 'staging_race' else 'reviewed selection\n'
                self.assertEqual((repo / 'selected.txt').read_text(), expected_selected)
                if scenario != 'unexpected_staging':
                    self.assertEqual(manager.git_at(repo, 'ls-files', '--stage', '--', 'unrelated.txt'), staged_before)
