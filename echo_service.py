#!/usr/bin/env python3
"""Local echo-only bridge. No shell or command execution."""
import json
import os
import socket
import socketserver
import stat
from pathlib import Path

SOCKET = Path(os.environ.get("BRIDGE_SOCKET", "/run/blacksheep-bridge/bridge.sock"))
LIMIT = 8192

class Handler(socketserver.StreamRequestHandler):
    def handle(self):
        self.request.settimeout(5)
        try:
            raw = self.rfile.readline(LIMIT + 1)
            if len(raw) > LIMIT or not raw.endswith(b"\n"):
                raise ValueError("Request too large or incomplete")
            data = json.loads(raw)
            if not isinstance(data, dict) or data.get("operation") != "echo":
                raise ValueError("Only the echo operation is supported")
            message = data.get("message", "")
            if not isinstance(message, str) or len(message) > 1000:
                raise ValueError("Message must be a string of at most 1000 characters")
            result = {"ok": True, "service": "blacksheep-bridge-python", "message": message}
        except (ValueError, socket.timeout):
            result = {"ok": False, "error": "Invalid echo request"}
        self.wfile.write(json.dumps(result).encode() + b"\n")

if __name__ == "__main__":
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
