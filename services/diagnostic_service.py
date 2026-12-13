#!/usr/bin/env python3
"""Local echo and fixed diagnostic command bridge. No shell execution."""
import json
import os
import socket
import socketserver
import stat
import subprocess
from pathlib import Path

SOCKET = Path(os.environ.get("BRIDGE_SOCKET", str(Path(__file__).resolve().parents[1] / "var/run/diagnostic/bridge.sock")))
LIMIT = 8192
ALLOW_COMMANDS = True
COMMANDS = {
    "pwd": ["/usr/bin/pwd"],
    "whoami": ["/usr/bin/whoami"],
    "uname -s": ["/usr/bin/uname", "-s"],
    "python3 --version": ["/usr/bin/python3", "--version"],
}


class Handler(socketserver.StreamRequestHandler):
    def handle(self):
        self.request.settimeout(5)
        trace = [{'file': 'services/diagnostic_service.py', 'step': 'request_received', 'ok': True}]
        try:
            raw = self.rfile.readline(LIMIT + 1)
            if len(raw) > LIMIT or not raw.endswith(b"\n"):
                raise ValueError("Request too large or incomplete")
            data = json.loads(raw)
            if not isinstance(data, dict):
                raise ValueError("Invalid request")
            operation = data.get("operation", "echo")
            if operation == "echo":
                message = data.get("message", "")
                if not isinstance(message, str) or len(message) > 1000:
                    raise ValueError("Invalid message")
                trace.append({'file': 'services/diagnostic_service.py', 'step': 'echo_generated', 'ok': True})
                result = {"ok": True, "service": "blacksheep-bridge-python", "message": message}
            elif operation == "command":
                if not ALLOW_COMMANDS:
                    raise ValueError("Diagnostic commands are disabled for this instance")
                command = data.get("command")
                if not isinstance(command, str) or command not in COMMANDS:
                    result = {"ok": False, "error": "Command not supported", "allowed_commands": list(COMMANDS)}
                else:
                    completed = subprocess.run(COMMANDS[command], shell=False,
                        cwd=str(Path(__file__).resolve().parent), stdin=subprocess.DEVNULL,
                        capture_output=True, text=True, timeout=2,
                        env={"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8"})
                    trace.append({'file': 'services/diagnostic_service.py', 'step': 'diagnostic_command_executed', 'ok': completed.returncode == 0})
                    result = {"ok": completed.returncode == 0, "service": "blacksheep-bridge-python",
                        "operation": "command", "command": command,
                        "stdout": completed.stdout, "stderr": completed.stderr,
                        "exit_code": completed.returncode}
            else:
                raise ValueError("Unknown operation")
        except (ValueError, socket.timeout, OSError, subprocess.TimeoutExpired):
            result = {"ok": False, "error": "Invalid request or diagnostic command failed"}
        trace.append({'file': 'services/diagnostic_service.py', 'step': 'response_ready', 'ok': result.get('ok') is True})
        result['trace'] = trace
        try:
            self.wfile.write(json.dumps(result).encode() + b"\n")
        except (BrokenPipeError, ConnectionResetError):
            pass  # A socket-only probe can disconnect without waiting for a response.

if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument('--config', required=True)
    args = parser.parse_args()
    config_path = Path(args.config).resolve()
    config = json.loads(config_path.read_text())
    root = Path(__file__).resolve().parents[1]
    if config.get('schema_version') != 4 or Path(config['application_root']).resolve() != root or config_path != root / 'var/config/instance.json':
        raise RuntimeError('Configuration must belong to this installation')
    ALLOW_COMMANDS = config.get('allow_diagnostic_commands',False) is True
    SOCKET = root / 'var/run/diagnostic/bridge.sock'
    # systemd creates the runtime directory. Refuse to replace an unexpected file.
    if SOCKET.exists() or SOCKET.is_symlink():
        if not stat.S_ISSOCK(SOCKET.lstat().st_mode):
            raise RuntimeError("Socket path contains an unexpected file")
        SOCKET.unlink()
    os.umask(0o007)
    with socketserver.UnixStreamServer(str(SOCKET), Handler) as server:
        os.chmod(SOCKET, 0o660)
        print("Echo bridge ready", flush=True)
        try:
            server.serve_forever()
        finally:
            SOCKET.unlink(missing_ok=True)
