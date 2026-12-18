"""Transactional DEV-only Apache HTTPS activation for registered projects.

Privileged caller must authenticate separately. This module never issues certificates,
changes DNS, executes project-provided scripts, or manages LIVE.
"""
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
try:
    from .https_manager import validate_https_plan
    from .https_vhost import render_dev_vhost
except ImportError:
    from https_manager import validate_https_plan
    from https_vhost import render_dev_vhost

CERT_ROOT = Path("/etc/letsencrypt/live")
SITES = Path("/etc/apache2/sites-available")
ENABLED = Path("/etc/apache2/sites-enabled")


def run_checked(argv, timeout=30):
    return subprocess.run(argv, check=True, stdin=subprocess.DEVNULL,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          timeout=timeout, text=True)


def validate_certificate(hostname, directory):
    path = Path(directory)
    if path.parent != CERT_ROOT or not re.fullmatch(r"[A-Za-z0-9._-]+", path.name):
        raise ValueError("Certificate outside managed lineage")
    if not path.is_dir():
        raise ValueError("Certificate lineage missing")
    cert = path / "fullchain.pem"
    key = path / "privkey.pem"
    if not cert.is_file() or not key.is_file():
        raise ValueError("Certificate or key missing")
    run_checked(["/usr/bin/openssl", "x509", "-in", str(cert),
                 "-noout", "-checkend", "86400"])
    run_checked(["/usr/bin/openssl", "verify", "-purpose", "sslserver",
                 "-verify_hostname", hostname, "-CApath", "/etc/ssl/certs",
                 "-untrusted", str(cert), str(cert)])
    pubcert = run_checked(["/usr/bin/openssl", "x509", "-in", str(cert),
                           "-pubkey", "-noout"]).stdout
    pubkey = run_checked(["/usr/bin/openssl", "pkey", "-in", str(key),
                          "-passin", "pass:", "-pubout"]).stdout
    if pubcert != pubkey:
        raise ValueError("Certificate private key mismatch")
    return path


def activate_dev_https(config, project, hostname, certificate_directory,
                       *, sites=SITES, enabled=ENABLED, runner=run_checked):
    plan = validate_https_plan(config, project, hostname)
    cert = validate_certificate(hostname, certificate_directory)
    sites, enabled = Path(sites), Path(enabled)
    # Never overwrite an unrelated site, and never follow a site-config symlink.
    target = sites / ("blacksheep-dev-" + project + ".conf")
    link = enabled / target.name
    if target.is_symlink() or link.exists() or link.is_symlink():
        raise ValueError("Existing Apache site requires explicit migration")
    content = render_dev_vhost(plan, str(cert))
    staged = None
    created = False
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8",
                                         dir=sites, prefix=".bridge-dev-", delete=False) as f:
            staged = Path(f.name)
            f.write(content)
        os.chmod(staged, 0o644)
        # Preflight the generated config independently before activation.
        if target.exists():
            raise ValueError("Refusing to overwrite Apache site")
        os.replace(staged, target)
        staged = None
        created = True
        link.symlink_to(target)
        runner(["/usr/sbin/apache2ctl", "-t"])
        runner(["/usr/bin/systemctl", "reload", "apache2"])
    except Exception:
        if link.is_symlink() and os.readlink(link) == str(target):
            link.unlink()
        if created and target.is_file() and not target.is_symlink():
            target.unlink()
        if staged is not None:
            staged.unlink(missing_ok=True)
        if created:
            runner(["/usr/sbin/apache2ctl", "-t"])
            runner(["/usr/bin/systemctl", "reload", "apache2"])
        raise
    return {"ok": True, "project": project, "environment": "dev",
            "hostname": hostname, "site": str(target), "activated": True}
