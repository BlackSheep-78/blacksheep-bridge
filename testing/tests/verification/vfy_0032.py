"""VFY-0032 — Unreachable host continues."""
import run_legacy
import test_playbook
from run_legacy import *
from test_playbook import *

class Test(test_playbook.PlaybookTests):
    def test_unreachable_host_continues(self):
        self.hosts = {'offline': {'environment': 'dev', 'url': 'http://127.0.0.1:0/'}, **self.hosts}
        self.assertEqual(self.run_book(), 1)
        report = json.loads(next((self.root / 'results' / 'playbooks').glob('*.json')).read_text())
        self.assertEqual(report['hosts'][0]['counts']['error'], case_count())
        self.assertEqual(report['hosts'][1]['counts']['passed'] + report['hosts'][1]['counts']['skipped'], case_count())
