"""Read-only, DEV-only Apache diagnostics for an allowlisted Bridge operation.

This module deliberately provides no shell, arbitrary paths, or service mutation.
The Bridge dispatcher must independently authorize callers before invoking it.
"""
import subprocess

COMMANDS = {
    "apache_vhosts": ("/usr/sbin/apache2ctl", "-S"),
    "apache_configtest": ("/usr/sbin/apache2ctl", "configtest"),
    "apache_service": ("/usr/bin/systemctl", "is-active", "apache2"),
}

def inspect(operation, *, environment="dev", runner=subprocess.run):
    if environment != "dev":
        raise PermissionError("Server diagnostics are DEV-only")
    if operation not in COMMANDS:
        raise ValueError("Unsupported server diagnostic")
    result = runner(
        list(COMMANDS[operation]), stdin=subprocess.DEVNULL,
        capture_output=True, text=True, timeout=15, check=False,
    )
    return {
        "operation": operation,
        "exit_code": result.returncode,
        "stdout": result.stdout[:12000],
        "stderr": result.stderr[:4000],
    }
