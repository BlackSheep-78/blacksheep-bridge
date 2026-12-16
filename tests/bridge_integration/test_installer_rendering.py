"""Render actual installer Apache heredocs without root or server changes."""
from pathlib import Path
import re
import subprocess
import unittest

SOURCE = Path(__file__).resolve().parents[2] / 'install-bridge.sh'


class InstallerRendering(unittest.TestCase):
    def render(self):
        text = SOURCE.read_text()
        block = re.findall(r'cat > "\$CONF" <<APACHE\n(.*?)\nAPACHE', text, re.S)[0]
        result = subprocess.run(['bash', '-c', 'SOURCE=/srv/apps/blacksheep-bridge\nAPI_HOST=dev.bridge.example.com\nAPI_PATH=/\nSECRETS_ROOT=/srv/secrets\ncat <<APACHE\n' + block + '\nAPACHE'], capture_output=True, text=True, check=True)
        return result.stdout

    def test_oauth_aliases_present(self):
        config = self.render()
        for route in ('/oauth/authorize', '/oauth/token', '/.well-known/oauth-authorization-server', '/.well-known/oauth-protected-resource'):
            self.assertIn('Alias "' + route + '"', config)

    def test_paths_expand_to_checkout(self):
        config = self.render()
        self.assertIn('DocumentRoot "/srv/apps/blacksheep-bridge/public"', config)
        self.assertNotIn('$SOURCE', config)

    def test_https_activation_is_handled(self):
        text = SOURCE.read_text()
        config = self.render()
        # Either configure TLS, or explicitly integrate with an existing TLS vhost.
        handled = ('<VirtualHost *:443>' in config or
                   ('configure-dev-tls.py' in text and '--mode apply' in text and '--mode restore' in text))
        self.assertTrue(handled, 'HTTPS URL validation was fixed, but this installer still only emits a port-80 vhost and does not update an existing TLS vhost')


if __name__ == '__main__':
    unittest.main(verbosity=2)
