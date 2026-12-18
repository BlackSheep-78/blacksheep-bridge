#!/usr/bin/env python3
"""AT-API-0049 isolated backend-fault harness.

Local plan/handler verification: python3 at49_fault_harness.py --self-test
Exact REST case: python3 at49_fault_harness.py --bridge-source /path/to/bridge --acceptance

The exact case launches eleven private, independent loopback PHP endpoints
with copied Bridge source. Six fault endpoints exercise actual socket paths:
absent, timed-out, and malformed diagnostic and deployment sockets. It does
not substitute synthetic HTTP responses or modify the source, systemd, Apache,
DEV or LIVE. All configuration and credentials are synthetic and temporary.
Run as an ordinary non-root user.
"""
from __future__ import annotations

import argparse
import contextlib
import dataclasses
import io
import json
import os
from pathlib import Path
import secrets
import shutil
import signal
import socket
import socketserver
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request


@dataclasses.dataclass(frozen=True)
class Fault:
    name: str
    status: int
    operation: str | None
    socket_path: str | None = None
    mode: str | None = None
    delay: float = 0


DIAGNOSTIC = "var/run/diagnostic/bridge.sock"
MANAGEMENT = "var/run/deploy/deploy.sock"
FAULTS = (
    Fault("missing_config", 503, None),
    Fault("invalid_config", 503, None),
    Fault("missing_token", 503, "echo"),
    Fault("missing_management_token", 401, "projects"),
    Fault("diagnostic_unavailable", 503, "status", DIAGNOSTIC, "absent"),
    Fault("management_unavailable", 503, "projects", MANAGEMENT, "absent"),
    # PHP diagnostic timeout is 5s, management is 15s. AT49's client is >=20s.
    Fault("diagnostic_timeout", 502, "status", DIAGNOSTIC, "timeout", 6.5),
    Fault("management_timeout", 502, "projects", MANAGEMENT, "timeout", 16.5),
    Fault("malformed_diagnostic", 502, "status", DIAGNOSTIC, "malformed"),
    Fault("malformed_management", 502, "projects", MANAGEMENT, "malformed"),
)
INVALID_JSON = b"at49-fixture: intentionally invalid JSON\n"


def require(condition, detail):
    if not condition:
        raise RuntimeError(detail)


def private_environment(root):
    home = root / "home"
    home.mkdir(mode=0o700)
    # No pre-existing test tokens, credentials, proxy or cloud settings inherited.
    return {"PATH": os.defpath + ":/usr/local/bin", "HOME": str(home),
            "LANG": "C.UTF-8", "PYTHONDONTWRITEBYTECODE": "1",
            "NO_PROXY": "127.0.0.1"}


def configure(root, url, fault, token):
    """Use a private application's own root/config and credential file."""
    for rel in ("var/config", "var/run/diagnostic", "var/run/deploy"):
        (root / rel).mkdir(parents=True, mode=0o700)
    secret_root = root / "secrets"
    token_file = secret_root / "blacksheep-bridge/token"
    token_file.parent.mkdir(parents=True, mode=0o700)
    config_path = root / "var/config/instance.json"
    name = fault.name if fault else "discovery"
    if name != "missing_config":
        if name == "invalid_config":
            config_path.write_text("{ invalid fixture json\n", encoding="utf-8")
        else:
            config_path.write_text(json.dumps({
                "schema_version": 4, "application_root": str(root),
                "project_root": str(root.parent), "profile": "authoring",
                "environment": "test", "api_url": url,
                "secrets_root": str(secret_root), "permissions": ["projects"],
                # Safe for *these loopback-only* endpoints and synthetic tokens.
                "allow_http_deployment": True, "allow_diagnostic_commands": False,
                "auto_test_install": False, "projects": {},
            }), encoding="utf-8")
        config_path.chmod(0o600)
    if name not in ("missing_token", "missing_management_token"):
        token_file.write_text(token, encoding="utf-8")
        token_file.chmod(0o600)


def handle_fault(fault, reader, writer, wait=time.sleep):
    """Exercise the actual Unix transport failure modes, not an HTTP stub."""
    request = reader.readline(786433)
    if not request.endswith(b"\n"):
        return
    if fault.mode == "timeout":
        # The peer remains connected without replying until PHP's read timeout.
        wait(fault.delay)
    elif fault.mode == "malformed":
        writer.write(INVALID_JSON)
        writer.flush()
    else:
        raise ValueError("Only timeout/malformed faults have a listening socket")


class FaultHandler(socketserver.StreamRequestHandler):
    def handle(self):
        try:
            self.request.settimeout(4)
            handle_fault(self.server.fault, self.rfile, self.wfile)
        except (BrokenPipeError, ConnectionResetError, TimeoutError, OSError):
            pass   # a timed-out PHP caller may already have disconnected


@contextlib.contextmanager
def serve_fault(root, fault):
    if fault.mode not in ("timeout", "malformed"):
        yield
        return
    path = root / fault.socket_path
    require(not path.exists() and not path.is_symlink(), "Unexpected fixture socket")
    require(len(os.fsencode(path)) < 100, "Temporary Unix socket path too long")
    with socketserver.ThreadingUnixStreamServer(str(path), FaultHandler) as server:
        server.daemon_threads = True
        server.fault = fault
        thread = threading.Thread(target=server.serve_forever,
                                  kwargs={"poll_interval": 0.05}, daemon=True)
        thread.start()
        try:
            yield
        finally:
            server.shutdown()
            thread.join(timeout=3)
            path.unlink(missing_ok=True)


def copy_source(source, dest, runner=False):
    """Copy the actual reviewed frontend and, once, the exact test runner."""
    for rel in ("public", "lib", "templates") + (("testing",) if runner else ()):
        origin = source / rel
        require(origin.is_dir() and not origin.is_symlink(), f"Missing source: {rel}")
        for item in origin.rglob("*"):
            require(not item.is_symlink(), f"Refusing source symlink in {rel}")
        shutil.copytree(origin, dest / rel,
                        ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "reports"))
    for rel in ("tools.manifest.json", "tools.manifest.schema.json"):
        origin = source / rel
        require(origin.is_file() and not origin.is_symlink(), f"Missing source: {rel}")
        shutil.copyfile(origin, dest / rel)
    require((dest / "public/index.php").is_file(), "Missing actual PHP entrypoint")


@contextlib.contextmanager
def php_server(php, root, port, env):
    with (root / "php.log").open("wb") as stream:
        process = subprocess.Popen(
            [php, "-d", "display_errors=0", "-S", f"127.0.0.1:{port}",
             "-t", str(root / "public")],
            cwd=root, env=env, stdin=subprocess.DEVNULL, stdout=stream,
            stderr=subprocess.STDOUT, start_new_session=True)
        try:
            deadline = time.monotonic() + 8
            while time.monotonic() < deadline:
                require(process.poll() is None, "Isolated PHP server exited unexpectedly")
                try:
                    with socket.create_connection(("127.0.0.1", port), timeout=0.25):
                        # Avoid reporting another owner's server as ours.
                        time.sleep(0.03)
                        require(process.poll() is None, "Loopback port bind failed")
                        break
                except OSError:
                    time.sleep(0.05)
            else:
                raise RuntimeError("Isolated PHP server not ready")
            yield
        finally:
            if process.poll() is None:
                os.killpg(process.pid, signal.SIGTERM)
                try:
                    process.wait(timeout=4)
                except subprocess.TimeoutExpired:
                    os.killpg(process.pid, signal.SIGKILL)
                    process.wait()


def port_number(used):
    for _ in range(50):
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            value = sock.getsockname()[1]
        if value not in used:
            used.add(value)
            return value
    raise RuntimeError("Unable to allocate distinct private loopback port")


def self_test():
    require(len(FAULTS) == len({x.name for x in FAULTS}) == 10, "Invalid fault plan")
    expected = {
        "missing_config": (503, None), "invalid_config": (503, None),
        "missing_token": (503, "echo"), "missing_management_token": (401, "projects"),
        "diagnostic_unavailable": (503, "status"),
        "management_unavailable": (503, "projects"),
        "diagnostic_timeout": (502, "status"), "management_timeout": (502, "projects"),
        "malformed_diagnostic": (502, "status"), "malformed_management": (502, "projects"),
    }
    require({x.name: (x.status, x.operation) for x in FAULTS} == expected,
            "Fault contract differs from AT49")
    # Verify per-case independent filesystem layout and fault intent without
    # running PHP, opening sockets or pretending to assert HTTP statuses.
    results = {}
    with tempfile.TemporaryDirectory(prefix="at49-plan-") as raw:
        base = Path(raw)
        for i, fault in enumerate(FAULTS):
            root = base / fault.name
            root.mkdir(mode=0o700)
            url = f"http://127.0.0.1:{30000+i}"
            configure(root, url, fault, "synthetic-only-token")
            config = root / "var/config/instance.json"
            token = root / "secrets/blacksheep-bridge/token"
            if fault.name == "missing_config":
                require(not config.exists(), "Missing config was created")
            elif fault.name == "invalid_config":
                invalid = False
                try:
                    json.loads(config.read_text(encoding="utf-8"))
                except json.JSONDecodeError:
                    invalid = True
                require(invalid, "Invalid config is actually valid")
            else:
                data = json.loads(config.read_text(encoding="utf-8"))
                require(data["application_root"] == str(root) and data["api_url"] == url
                        and data["allow_http_deployment"], "Unisolated fixture configuration")
            require(token.exists() == (fault.name not in
                    ("missing_token", "missing_management_token")), "Incorrect token fixture")
            if fault.socket_path:
                require((root / fault.socket_path).parent.is_dir(), "Socket directory missing")
                require(not (root / fault.socket_path).exists(), "Unexpected socket in plan")
            if fault.mode in ("timeout", "malformed"):
                response, waiting = io.BytesIO(), []
                handle_fault(fault, io.BytesIO(b'{"operation":"echo"}\n'),
                             response, waiting.append)
                if fault.mode == "timeout":
                    timeout = 5 if fault.socket_path == DIAGNOSTIC else 15
                    require(waiting == [fault.delay] and timeout < fault.delay < 20
                            and not response.getvalue(), "Fault does not exceed PHP timeout")
                else:
                    require(response.getvalue().endswith(b"\n") and not waiting,
                            "Malformed handler did not return a newline-terminated payload")
                    rejected = False
                    try:
                        json.loads(response.getvalue())
                    except (ValueError, UnicodeError):
                        rejected = True
                    require(rejected, "Malformed handler emitted valid JSON")
            results[fault.name] = "PLAN_AND_HANDLER_PASS"
    return {"scope": "local fixture plan/handler checks only; NO HTTP or Unix sockets",
            "scenarios": results}


def run_acceptance(source):
    php = shutil.which("php")
    require(php, "PHP CLI is required for exact acceptance")
    require((source / "testing/tests/acceptance/at_api_0049.py").is_file(),
            "Exact AT49 acceptance case missing")
    # Fail before any setup if this machine cannot create UNIX sockets.
    with socket.socket(socket.AF_UNIX):
        pass
    with tempfile.TemporaryDirectory(prefix="at49-") as raw, contextlib.ExitStack() as stack:
        root = Path(raw).resolve()
        os.chmod(root, 0o700)
        env = private_environment(root)
        used, fixture_json, token_envs = set(), {}, {}
        base_url, runner_root = "", None
        for i, fault in enumerate((None,) + FAULTS):
            # Short names avoid the AF_UNIX address-length limit.
            app = root / ("e" + str(i))
            app.mkdir(mode=0o700)
            copy_source(source, app, runner=(fault is None))
            port = port_number(used)
            url = f"http://127.0.0.1:{port}"
            token = secrets.token_urlsafe(40)
            configure(app, url, fault, token)
            if fault is None:
                base_url, runner_root = url, app
                token_envs["BRIDGE_TEST_TOKEN"] = token
            else:
                env_name = "BRIDGE_TEST_FAULT_" + str(i)
                fixture_json[fault.name] = {"url": url, "token_env": env_name}
                token_envs[env_name] = token
                stack.enter_context(serve_fault(app, fault))
            stack.enter_context(php_server(php, app, port, env))
        # The base instance is a healthy discovery endpoint. This case does
        # not require or imply full backend health for it.
        with urllib.request.urlopen(base_url, timeout=3) as response:
            require(response.status == 200 and json.load(response).get("ok") is True,
                    "Healthy isolated discovery check failed")
        require(len(used) == 11 and len(fixture_json) == 10,
                "Expected eleven distinct isolated endpoints")
        test_env = dict(env, **token_envs, BRIDGE_TEST_ALLOW_FIXTURES="1",
                        BRIDGE_TEST_FAILURE_ENDPOINTS=json.dumps(fixture_json))
        completed = subprocess.run(
            [sys.executable, str(runner_root / "testing/play.py"),
             "--playbook", "acceptance", "--test", "AT-API-0049",
             "--host", "dev", "--url", base_url],
            cwd=runner_root, env=test_env, stdin=subprocess.DEVNULL,
            timeout=300, capture_output=True, text=True)
        def redact(output):
            for token in token_envs.values():
                output = output.replace(token, "[REDACTED]")
            return output
        print(redact(completed.stdout))
        if completed.stderr:
            print(redact(completed.stderr), file=sys.stderr)
        require(completed.returncode == 0,
                f"Exact acceptance runner exited {completed.returncode}")
        reports = list((runner_root / "testing/reports").glob("run-*.json"))
        require(len(reports) == 1, "Expected one isolated JSON report")
        report = json.loads(reports[0].read_text(encoding="utf-8"))
        tests = report.get("tests")
        require(isinstance(tests, list) and len(tests) == 1
                and tests[0].get("id") == "AT-API-0049"
                and tests[0].get("result") == "PASS"
                and report.get("terminal_status") == "COMPLETED",
                "Exact acceptance did not record an actual PASS")
        return {"scope": "exact AT-API-0049 through eleven independent loopback PHP endpoints",
                "acceptance_report": {"id": tests[0]["id"], "result": tests[0]["result"],
                    "duration_seconds": tests[0]["duration_seconds"]},
                "scenarios": {fault.name: "PASS" for fault in FAULTS}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bridge-source", type=Path)
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--self-test", action="store_true")
    modes.add_argument("--acceptance", action="store_true")
    args = parser.parse_args()
    require(os.geteuid() != 0, "Run this disposable harness as a non-root user")
    if args.self_test:
        print(json.dumps(self_test(), indent=2))
    else:
        require(args.bridge_source is not None, "Exact acceptance requires --bridge-source")
        source = args.bridge_source.resolve(strict=True)
        print(json.dumps(run_acceptance(source), indent=2))


if __name__ == "__main__":
    main()
