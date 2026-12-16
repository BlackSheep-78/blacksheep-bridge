import importlib.util
from pathlib import Path
import tempfile
import re
import json
import unittest

BASE = Path(__file__).parent
spec = importlib.util.spec_from_file_location('tls', BASE.resolve().parents[1] / 'configure-dev-tls.py')
tls = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tls)


class TLSIntegration(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.available = Path(self.tmp.name) / 'available'
        self.enabled = Path(self.tmp.name) / 'enabled'
        self.available.mkdir()
        self.enabled.mkdir()
        self.path = self.available / 'bridge.conf'
        self.live = '<VirtualHost *:443>\nServerName live.bridge.blacksheep-node-c04fe.com\nSSLCertificateFile /live.pem\n</VirtualHost>\n'
        self.dev = '<VirtualHost *:443>\nServerName ' + tls.HOST + '\nSSLCertificateFile /dev.pem\nSSLCertificateKeyFile /dev.key\n</VirtualHost>\n'
        self.path.write_text(self.live + self.dev)
        (self.enabled / self.path.name).symlink_to(self.path)

    def plan(self, host=tls.HOST):
        return tls.plan(self.available, self.enabled, host, '/srv/apps/blacksheep-bridge', '/srv/secrets')

    def test_only_dev_changes_and_certificates_preserved(self):
        path, old, new = self.plan()
        self.assertTrue(new.startswith(self.live))
        self.assertIn('SSLCertificateFile /dev.pem', new)
        self.assertIn('SSLCertificateKeyFile /dev.key', new)
        self.assertIn('AliasMatch "^/mcp$"', new)
        self.assertEqual(self.path.read_text(), old)

    def test_idempotent_routes(self):
        path, old, new = self.plan()
        path.write_text(new)
        self.assertEqual(self.plan()[2], new)

    def test_dev_oauth_issuer_is_configured(self):
        new = self.plan()[2]
        self.assertIn('SetEnv BRIDGE_OAUTH_ISSUER "https://' + tls.HOST + '"', new)
        self.assertNotIn('BRIDGE_OAUTH_ISSUER "http://', new)

    def test_production_host_rejected(self):
        with self.assertRaises(ValueError):
            self.plan('live.bridge.blacksheep-node-c04fe.com')

    def test_disabled_vhost_rejected(self):
        (self.enabled / self.path.name).unlink()
        with self.assertRaises(ValueError):
            self.plan()

    def test_enabled_link_to_conf_available(self):
        config_dir = Path(self.tmp.name) / 'conf-available'
        config_dir.mkdir()
        target = config_dir / 'actual-tls.conf'
        target.write_text(self.live + self.dev)
        self.path.unlink()
        (self.enabled / self.path.name).unlink()
        self.path.symlink_to(target)
        (self.enabled / 'different-enabled-name.conf').symlink_to(self.path)
        selected, old, new = self.plan()
        self.assertEqual(selected, target)
        self.assertTrue(new.startswith(self.live))
        backup = Path(self.tmp.name) / 'backup'
        backup.mkdir()
        tls.apply_plan(selected, old, new, backup)
        tls.restore_backup(backup, self.available)
        self.assertEqual(target.read_text(), old)

    def test_regular_file_directly_in_sites_enabled(self):
        target = self.enabled / 'direct-dev-tls.conf'
        (self.enabled / self.path.name).unlink()
        self.path.unlink()
        target.write_text(self.live + self.dev)
        selected, old, new = self.plan()
        self.assertEqual(selected, target)
        self.assertTrue(new.startswith(self.live))
        backup = Path(self.tmp.name) / 'backup'
        backup.mkdir()
        tls.apply_plan(selected, old, new, backup)
        self.assertEqual(target.read_text(), new)
        tls.restore_backup(backup, self.available, self.enabled)
        self.assertEqual(target.read_text(), old)

    def test_enabled_link_outside_configuration_roots_rejected(self):
        target = Path(self.tmp.name) / 'outside.conf'
        target.write_text(self.dev)
        self.path.unlink()
        (self.enabled / self.path.name).unlink()
        (self.enabled / 'external.conf').symlink_to(target)
        with self.assertRaises(ValueError):
            self.plan()

    def test_ambiguous_vhost_rejected(self):
        self.path.write_text(self.live + self.dev + self.dev)
        with self.assertRaises(ValueError):
            self.plan()

    def test_unmanaged_alias_rejected(self):
        self.path.write_text(self.dev.replace('</VirtualHost>', 'Alias "/mcp" "/wrong.php"\n</VirtualHost>'))
        with self.assertRaises(ValueError):
            self.plan()

    def test_metadata_aliases_exact(self):
        new = self.plan()[2]
        patterns = re.findall(r'AliasMatch "([^"]+)"', new)
        for path in ('/.well-known/oauth-protected-resource/mcp', '/.well-known/oauth-protected-resource/mcp.php'):
            self.assertEqual(sum(bool(re.fullmatch(pattern, path)) for pattern in patterns), 1)
        self.assertFalse(any(re.fullmatch(pattern, '/.well-known/oauth-protected-resource/mcp.php/extra') for pattern in patterns))

    def test_apply_and_restore_original_bytes(self):
        backup = Path(self.tmp.name) / 'backup'
        backup.mkdir()
        target, old, new = self.plan()
        tls.apply_plan(target, old, new, backup)
        self.assertEqual(target.read_text(), new)
        tls.restore_backup(backup, self.available)
        self.assertEqual(target.read_text(), old)

    def test_existing_backup_rejected(self):
        backup = Path(self.tmp.name) / 'backup'
        backup.mkdir()
        target, old, new = self.plan()
        tls.apply_plan(target, old, new, backup)
        with self.assertRaises(ValueError):
            tls.apply_plan(target, new, new, backup)
        self.assertEqual((backup / 'tls-original.conf').read_text(), old)

    def test_concurrent_change_preserved(self):
        backup = Path(self.tmp.name) / 'backup'
        backup.mkdir()
        target, old, new = self.plan()
        target.write_text(old + '# concurrent edit\n')
        with self.assertRaises(ValueError):
            tls.apply_plan(target, old, new, backup)
        self.assertTrue(target.read_text().endswith('# concurrent edit\n'))

    def test_restore_cannot_write_outside_allowed_directory(self):
        backup = Path(self.tmp.name) / 'backup'
        backup.mkdir()
        victim = Path(self.tmp.name) / 'unrelated.conf'
        victim.write_text('preserve')
        (backup / 'tls-target.json').write_text(json.dumps({'path': str(victim)}))
        (backup / 'tls-original.conf').write_text('overwrite')
        with self.assertRaises(ValueError):
            tls.restore_backup(backup, self.available)
        self.assertEqual(victim.read_text(), 'preserve')


if __name__ == '__main__':
    unittest.main(verbosity=2)
