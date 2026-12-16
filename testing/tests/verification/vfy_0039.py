"""VFY-0039 — Nested groups mixed pairs and run id."""
import run_legacy
import test_playbook
from run_legacy import *
from test_playbook import *

class Test(test_playbook.PlaybookTests):
    def test_nested_groups_mixed_pairs_and_run_id(self):
        self.grouped()
        self.assertEqual(self.run_book(True), 0)
        root = self.root / 'results'
        combined = json.loads(next((root / 'playbooks').glob('*.json')).read_text())
        self.assertEqual(len(combined['plan']), 3)
        self.assertEqual([r['counts']['passed'] for r in combined['hosts']], [2, 1])
        for folder in ('summaries', 'details'):
            for path in (root / folder).glob('*.json'):
                report = json.loads(path.read_text())
                self.assertEqual(report['run_id'], combined['run_id'])
                self.assertTrue(all((t['run_id'] == combined['run_id'] and t['host_id'] == report['host_id'] for t in report['tests'])))
        self.assertEqual(self.run_book(True), 0)
        ids = [json.loads(p.read_text())['run_id'] for p in (root / 'playbooks').glob('*.json')]
        self.assertEqual(len(set(ids)), 2)
