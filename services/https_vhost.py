"""Generate a deterministic, DEV-only Apache HTTPS vhost from a validated plan.

Pure rendering: no shell, filesystem writes, service restarts or certificate issuance.
"""
from pathlib import Path
import re


def render_dev_vhost(plan, certificate_directory):
    if not isinstance(plan, dict) or plan.get("environment") != "dev":
        raise ValueError("DEV plan required")
    if plan.get("ready_to_activate") is not False or plan.get("certificate_required") is not True:
        raise ValueError("Unvalidated plan")
    hostname = plan.get("hostname")
    root = plan.get("document_root")
    if not isinstance(hostname, str) or not re.fullmatch(r"[a-z0-9.-]+", hostname):
        raise ValueError("Invalid hostname")
    if not isinstance(root, str) or not Path(root).is_absolute() or any(x in root for x in ('"', '\\n', '\\r')):
        raise ValueError("Unsafe document root")
    if not isinstance(certificate_directory, str) or not re.fullmatch(r"/etc/letsencrypt/live/[a-zA-Z0-9._-]+", certificate_directory):
        raise ValueError("Invalid certificate directory")
    if ".." in Path(certificate_directory).parts:
        raise ValueError("Certificate traversal")
    return (
        "# Managed by Blacksheep Bridge DEV HTTPS\n"
        f"<VirtualHost *:80>\n    ServerName {hostname}\n"
        f"    Redirect 308 / https://{hostname}/\n</VirtualHost>\n"
        f"<VirtualHost *:443>\n    ServerName {hostname}\n"
        "    SSLEngine on\n"
        f"    SSLCertificateFile {certificate_directory}/fullchain.pem\n"
        f"    SSLCertificateKeyFile {certificate_directory}/privkey.pem\n"
        f"    DocumentRoot \"{root}\"\n"
        f"    <Directory \"{root}\">\n"
        "        Require all granted\n        Options -Indexes\n"
        "        AllowOverride None\n    </Directory>\n</VirtualHost>\n"
    )
