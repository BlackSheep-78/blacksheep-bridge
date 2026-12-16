"""AT-API-0037 — Git status."""
import run_legacy
import test_playbook
from run_legacy import *
from test_playbook import *

class Test(run_legacy.Acceptance):
    def test_AT_API_0037_git_status(self):
        fixture_project = os.environ.get('BRIDGE_TEST_GIT_PROJECT')
        local = None
        if fixture_project:
            project, entry = self.git_project()
        else:
            project = 'blacksheep-bridge'
            status, registry = self.management('projects')
            self.assertEqual(status, 200)
            self.assertIs(registry.get('ok'), True)
            entries = [p for p in registry['projects'] if p['project'] == project]
            self.assertEqual(len(entries), 1)
            entry = entries[0]
            if 'git_status' not in entry['actions']:
                self.skipTest('Git status is unavailable on this instance')
            config_path = Path(self.instance_config)
            if config_path.is_file():
                config = json.loads(config_path.read_text(encoding='utf-8'))
                if config.get('api_url', '').rstrip('/') == self.url.rstrip('/'):
                    local = Path(config['application_root'])
    
        def snapshot():
    
            def git(*args):
                return subprocess.check_output(['git', '--literal-pathspecs', '-c', 'core.hooksPath=/dev/null', '-c', 'core.fsmonitor=false', '-C', str(local), *args], text=True, timeout=10).strip()
            return (git('rev-parse', 'HEAD'), git('symbolic-ref', '--short', 'HEAD'), git('status', '--porcelain=v1', '--untracked-files=normal'))
        before = snapshot() if local else None
        status, result = self.management('git_status', project=project)
        self.assertEqual(status, 200)
        self.assertIs(result.get('ok'), True)
        self.assertEqual(result.get('project'), project)
        self.assertRegex(result.get('head', ''), '^[0-9a-f]{40}$')
        self.assertIs(result.get('truncated'), False)
        self.assertIsInstance(entry['branch'], str)
        self.assertTrue(entry['branch'])
        self.assertIsInstance(result.get('status'), str)
        for line in result['status'].splitlines():
            self.assertGreaterEqual(len(line), 4)
            self.assertEqual(line[2], ' ')
            self.assertTrue(all((c in ' MADRCU?!T' for c in line[:2])))
            self.assertTrue(line[3:])
        if before is not None:
            self.assertEqual(snapshot(), before, 'Repository changed while checking status; rerun')
            self.assertEqual(result['head'], before[0], 'API HEAD differs from Git')
            self.assertEqual(entry['branch'], before[1], 'API branch differs from Git')
            self.assertEqual(result['status'], before[2], 'API changed-file status differs from Git')
        if fixture_project:
            codes = {line[3:]: line[:2] for line in result['status'].splitlines()}
            self.assertEqual(codes.get('staged.txt'), 'M ')
            self.assertEqual(codes.get('unstaged.txt'), ' M')
            self.assertEqual(codes.get('untracked.txt'), '??')
