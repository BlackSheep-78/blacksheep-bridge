"""VFY-0055 — Catalog registry matches executable checks."""
import run_legacy
import test_playbook
from run_legacy import *
from test_playbook import *

class Test(test_playbook.RegistryTests):
    def test_catalog_registry_matches_executable_checks(self):
        import json
        from pathlib import Path
        root = Path(__file__).resolve().parents[2]
        catalog = json.loads((root / 'tests.json').read_text())['tests']
        ids = [entry['id'] for entry in catalog]
        self.assertEqual(len(ids), 105)
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(sum(t['category'] == 'acceptance' for t in catalog), 50)
        self.assertEqual(sum(t['category'] == 'verification' for t in catalog), 55)
        for entry in catalog:
            self.assertTrue((root / entry['file']).is_file(), entry['id'])
        for name in ('all', 'acceptance', 'verification'):
            selection = json.loads((root / 'playbooks' / (name + '.json')).read_text())['selection']
            self.assertTrue(set(selection['categories']) <= {'acceptance', 'verification'})
