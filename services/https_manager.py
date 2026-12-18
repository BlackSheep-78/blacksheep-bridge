"""Generic DEV HTTPS plan validation for registered Bridge projects.

No commands are executed, and no Apache configuration is changed by this module.
"""
import ipaddress
import re
from pathlib import Path

HOST = re.compile(r"(?=.{1,253}\Z)[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)+\Z")
PROJECT = re.compile(r"[a-z0-9][a-z0-9_-]*\Z")


def validate_https_plan(config, project, hostname, *, environment="dev"):
    if environment != "dev" or config.get("environment") != "dev":
        raise ValueError("HTTPS management is DEV-only")
    if not isinstance(project, str) or not PROJECT.fullmatch(project):
        raise ValueError("Invalid project")
    registry = config.get("projects", {})
    if project not in registry:
        raise ValueError("Project is not registered")
    if not isinstance(hostname, str) or not HOST.fullmatch(hostname):
        raise ValueError("Invalid DNS hostname")
    if hostname.startswith("live.") or ".live." in hostname:
        raise ValueError("LIVE hostname forbidden")
    # The DNS namespace is administrator-configured, never client-selected.
    suffixes = config.get("https_dev_domains", [])
    if not isinstance(suffixes, list) or not suffixes or not all(
        isinstance(x, str) and HOST.fullmatch(x) for x in suffixes
    ):
        raise ValueError("No trusted DEV DNS namespace configured")
    if not any(hostname == suffix or hostname.endswith("." + suffix) for suffix in suffixes):
        raise ValueError("Hostname outside approved DEV namespace")
    entry = registry[project]
    root = Path(config["project_root"]).resolve(strict=True)
    repo = Path(entry["repository"])
    if repo.is_symlink() or repo.resolve(strict=True) != root / project:
        raise ValueError("Project checkout mismatch")
    public = repo / "public"
    if public.is_symlink() or not public.is_dir() or public.resolve(strict=True) != repo / "public":
        raise ValueError("No safe project public directory")
    return {
        "project": project, "environment": "dev", "hostname": hostname,
        "document_root": str(public), "certificate_required": True,
        "requires_privileged_activation": True, "ready_to_activate": False,
    }
