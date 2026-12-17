#!/usr/bin/env python3
"""Disposable localhost-only REST integration regression tests.

Run from the candidate directory with Python 3 and PHP CLI installed:
    python3 test_rest_manifest.py

Copies only candidate adapter/loader/core/manifests into a new temporary root;
never reads a production token or contacts a production worker. The UNIX socket
worker is a synthetic echo/denial fixture, not a path-confinement test of the
actual deployment worker. No network requests leave 127.0.0.1.
"""

import copy
import json
import os
from pathlib import Path
import shutil
import socket
import socketserver
import subprocess
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request


SOURCE = Path(__file__).resolve().parent
FIXTURE_TOKEN = "bridge-fixture-deployment-token"
FIXTURE_SHA256 = "0123456789abcdef" * 4
MANAGED = ("projects", "list", "read", "write")


def minimal_payload(name):
    """A harmless synthetic request for each manifest-managed operation."""
    if name == "read":
        return {"action": name, "path": "README.md"}
    if name == "write":
        return {"action": name, "path": "fixture.txt", "content": "fixture", "create": True}
    return {"action": name}


class FixtureWorkerHandler(socketserver.StreamRequestHandler):
    def handle(self):
        self.connection.settimeout(3)
        wire = self.rfile.readline(786435)
        if not wire.endswith(b"\n"):
            return
        payload = json.loads(wire)
        with self.server.calls_lock:
            self.server.calls.append(payload)
        if payload.get("path") == "fixture-worker-denied":
            response = {"ok": False, "error": "Fixture worker rejected path"}
        else:
            response = {"ok": True, "payload": payload}
        self.wfile.write(json.dumps(response).encode() + b"\n")
        self.wfile.flush()


class FixtureWorker(socketserver.UnixStreamServer):
    def __init__(self, path):
        self.calls = []
        self.calls_lock = threading.Lock()
        super().__init__(str(path), FixtureWorkerHandler)

    def snapshot(self):
        with self.calls_lock:
            return list(self.calls)

    def reset(self):
        with self.calls_lock:
            self.calls.clear()


class RestManifestIntegration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        php = shutil.which("php")
        if not php:
            raise RuntimeError("PHP CLI is required; integration tests have NOT run")
        cls.temp = tempfile.TemporaryDirectory(prefix="bridge-rest-test-")
        cls.addClassCleanup(cls.temp.cleanup)
        cls.root = Path(cls.temp.name)
        for relative in (
            "public/index.php",
            "lib/bridge_core.php",
            "lib/tools_manifest.php",
            "tools.manifest.json",
            "tools.manifest.schema.json",
        ):
            output = cls.root / relative
            output.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(SOURCE / relative, output)
        cls.original_manifest = json.loads((cls.root / "tools.manifest.json").read_text())
        worker_path = cls.root / "var/run/deploy/deploy.sock"
        worker_path.parent.mkdir(parents=True)
        cls.worker = FixtureWorker(worker_path)
        cls.worker_thread = threading.Thread(target=cls.worker.serve_forever, daemon=True)
        cls.worker_thread.start()
        cls.addClassCleanup(cls.stop_worker)
        secret_root = cls.root / "fixture-secrets"
        (secret_root / "blacksheep-bridge").mkdir(parents=True)
        (secret_root / "blacksheep-bridge/token").write_text(FIXTURE_TOKEN + "\n")
        (cls.root / "var/config").mkdir(parents=True)
        # Reserve a loopback port briefly. The readiness check reports errors if a
        # concurrent process claims it before PHP starts.
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
            listener.bind(("127.0.0.1", 0))
            port = listener.getsockname()[1]
        cls.base = f"http://127.0.0.1:{port}/"
        cls.original_instance = {
            "schema_version": 4,
            "application_root": str(cls.root),
            "environment": "dev",
            "api_url": cls.base,
            "secrets_root": str(secret_root),
            "permissions": [*MANAGED, "scan"],
            "profile": "authoring",
            "allow_http_deployment": True,
            "allow_diagnostic_commands": False,
        }
        cls.write_instance(cls.original_instance)
        cls.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        cls.log_path = cls.root / "php-test.log"
        # Avoid an inherited setting that starts several PHP CLI server workers.
        child_env = os.environ.copy()
        child_env.pop("PHP_CLI_SERVER_WORKERS", None)
        with cls.log_path.open("wb") as log:
            cls.process = subprocess.Popen(
                [php, "-d", "display_errors=0", "-S", f"127.0.0.1:{port}", "-t", str(cls.root / "public")],
                cwd=cls.root,
                env=child_env,
                stdin=subprocess.DEVNULL,
                stdout=log,
                stderr=subprocess.STDOUT,
            )
        cls.addClassCleanup(cls.stop_php)
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            if cls.process.poll() is not None:
                raise RuntimeError(f"PHP server stopped: {cls.log_path.read_text()}")
            try:
                status, body = cls.request_json("GET", "?test=php")
                if status == 200 and body.get("service") == "blacksheep-bridge-php":
                    break
            except (OSError, ValueError, urllib.error.URLError):
                time.sleep(0.05)
        else:
            raise RuntimeError(f"PHP fixture unavailable: {cls.log_path.read_text()}")

    @classmethod
    def stop_php(cls):
        if cls.process.poll() is None:
            cls.process.terminate()
            try:
                cls.process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                cls.process.kill()
                cls.process.wait(timeout=5)

    @classmethod
    def stop_worker(cls):
        cls.worker.shutdown()
        cls.worker.server_close()
        cls.worker_thread.join(timeout=3)

    @classmethod
    def write_instance(cls, data):
        (cls.root / "var/config/instance.json").write_text(json.dumps(data))

    @classmethod
    def request_json(cls, method, suffix="", payload=None, token=None):
        headers = {}
        body = None
        if payload is not None:
            body = json.dumps(payload).encode()
            headers["Content-Type"] = "application/json"
        if token is not None:
            headers["X-Bridge-Deploy-Token"] = token
        req = urllib.request.Request(cls.base + suffix, data=body, method=method, headers=headers)
        try:
            with cls.opener.open(req, timeout=5) as response:
                return response.status, json.loads(response.read())
        except urllib.error.HTTPError as error:
            with error:
                return error.code, json.loads(error.read())

    def setUp(self):
        self.manifest = copy.deepcopy(self.original_manifest)
        self.instance = copy.deepcopy(self.original_instance)
        self.save_manifest()
        self.write_instance(self.instance)
        self.worker.reset()

    def save_manifest(self):
        (self.root / "tools.manifest.json").write_text(json.dumps(self.manifest))

    def tool(self, name):
        return next(t for t in self.manifest["tools"] if t["name"] == name)

    def discover(self):
        status, body = self.request_json("GET")
        self.assertEqual(status, 200, body)
        self.assertTrue(body["ok"])
        return next(r for r in body["requests"] if r.get("header") == "X-Bridge-Deploy-Token")

    def post(self, payload, token=FIXTURE_TOKEN):
        return self.request_json("POST", payload=payload, token=token)

    def assert_rejected(self, payload, status, message=None, token=FIXTURE_TOKEN):
        before = self.worker.snapshot()
        actual, body = self.post(payload, token)
        self.assertEqual(actual, status, body)
        self.assertIs(body["ok"], False)
        if message is not None:
            self.assertEqual(body["error"], message)
        self.assertEqual(self.worker.snapshot(), before, "Rejected request reached worker")

    def assert_dispatched(self, payload):
        before = self.worker.snapshot()
        status, body = self.post(payload)
        self.assertEqual(status, 200, body)
        self.assertIs(body["ok"], True)
        self.assertEqual(body["payload"], payload)
        self.assertEqual(self.worker.snapshot(), before + [payload])

    def assert_hidden(self, request, name):
        self.assertNotIn(name, request["actions"])
        self.assertNotIn(name, request["parameters"])
        files = request["parameters"].get("files", {})
        self.assertNotIn(name, files.get("actions", []))
        self.assertNotIn(name, files, "Hidden tool leaked a legacy file example")
        if name == "projects":
            self.assertNotIn("discovery", request["project_selection"])

    def test_discovery_all_managed_tools_enabled(self):
        request = self.discover()
        for name in MANAGED:
            self.assertIn(name, request["actions"])
            definition = request["parameters"][name]
            self.assertEqual(definition["action"], name)
            self.assertEqual(definition["inputSchema"], self.tool(name)["inputSchema"])
            self.assertEqual(definition["description"], self.tool(name)["description"])
            self.assertNotIn("x-bridge", definition)
        self.assertTrue(set(("list", "read", "write")).issubset(request["parameters"]["files"]["actions"]))
        self.assertEqual(request["project_selection"]["discovery"], {"action": "projects"})

    def test_discovery_list_disabled(self):
        self.tool("list")["x-bridge"]["enabled"] = False
        self.save_manifest()
        request = self.discover()
        self.assert_hidden(request, "list")
        self.assertIn("read", request["parameters"]["files"]["actions"])
        self.assertIn("projects", request["actions"])
        self.assert_rejected({"action": "list"}, 403, "Tool disabled for this transport")
        self.assert_dispatched({"action": "read", "path": "README.md"})

    def test_discovery_list_missing_no_legacy_fallback(self):
        self.manifest["tools"] = [self.tool("projects")]
        self.save_manifest()
        self.assert_hidden(self.discover(), "list")
        self.assert_rejected({"action": "list"}, 403, "Tool unavailable")
        self.assert_dispatched({"action": "projects"})

    def test_discovery_list_not_permitted(self):
        self.instance["permissions"].remove("list")
        self.write_instance(self.instance)
        self.assert_hidden(self.discover(), "list")
        self.assert_rejected({"action": "list"}, 400, "Action is unavailable in this instance; consult discovery actions")

    def test_discovery_list_mcp_only(self):
        self.tool("list")["x-bridge"]["transports"] = ["mcp"]
        self.save_manifest()
        self.assert_hidden(self.discover(), "list")
        self.assert_rejected({"action": "list"}, 403, "Tool disabled for this transport")

    def test_discovery_projects_not_available(self):
        self.tool("projects")["x-bridge"]["enabled"] = False
        self.save_manifest()
        request = self.discover()
        self.assert_hidden(request, "projects")
        self.assertIn("list", request["actions"])
        self.assert_rejected({"action": "projects"}, 403, "Tool disabled for this transport")
        self.assert_dispatched({"action": "list"})

    def test_projects_valid_arguments(self):
        self.assert_dispatched({"action": "projects"})
        self.assert_dispatched({"action": "projects", "environment": "dev"})

    def test_list_valid_arguments_pagination(self):
        self.assert_dispatched({"action": "list"})
        self.assert_dispatched({"action": "list", "project": "fixture", "path": "docs", "environment": "dev", "offset": 0, "limit": 500})
        self.assert_dispatched({"action": "list", "offset": 9, "limit": 1})

    def test_all_managed_tools_invalid_credentials(self):
        for action in MANAGED:
            with self.subTest(action=action, token="wrong"):
                self.assert_rejected(minimal_payload(action), 401, "Invalid deployment token", token="wrong")
            with self.subTest(action=action, token="missing"):
                self.assert_rejected(minimal_payload(action), 401, "Missing or invalid bridge token", token=None)

    def test_https_gate_preserved(self):
        self.instance["allow_http_deployment"] = False
        self.write_instance(self.instance)
        for action in MANAGED:
            with self.subTest(action=action):
                self.assert_rejected(minimal_payload(action), 403, "Deployment requests require HTTPS")

    def test_invalid_args(self):
        invalid = [
            {"action": "projects", "path": "docs"},
            {"action": "projects", "environment": 1},
            {"action": "list", "unknown": True},
            {"action": "list", "path": {}},
            {"action": "list", "project": None},
            {"action": "list", "offset": -1},
            {"action": "list", "offset": True},
            {"action": "list", "offset": "0"},
            {"action": "list", "offset": 0.5},
            {"action": "list", "limit": 0},
            {"action": "list", "limit": 501},
            {"action": "list", "limit": "100"},
            {"action": "list", "limit": 10.0},
        ]
        for payload in invalid:
            with self.subTest(payload=payload):
                self.assert_rejected(payload, 400, "Invalid tool arguments")

    def test_environment_mismatch(self):
        for action in MANAGED:
            with self.subTest(action=action):
                self.assert_rejected({**minimal_payload(action), "environment": "live"}, 400, "Environment mismatch")

    def test_malformed_manifest_closed_for_managed_tools_only(self):
        (self.root / "tools.manifest.json").write_text("{malformed")
        request = self.discover()
        for action in MANAGED:
            with self.subTest(action=action):
                self.assert_hidden(request, action)
                self.assert_rejected(minimal_payload(action), 503, "Tool manifest unavailable")
        self.assertIn("scan", request["actions"])
        self.assert_dispatched({"action": "scan", "path": "docs"})

    def test_legacy_scan_unchanged(self):
        payload = {"action": "scan", "path": "docs"}
        self.assert_dispatched(payload)
        self.instance["permissions"].remove("scan")
        self.write_instance(self.instance)
        self.assert_rejected(payload, 400, "Action is unavailable in this instance; consult discovery actions")
        self.assertNotIn("scan", self.discover()["actions"])

    def test_unknown_action_does_not_dispatch(self):
        self.assert_rejected({"action": "fixture-unknown"}, 400, "Action is unavailable in this instance; consult discovery actions")

    def test_worker_denial_preserved(self):
        for action in ("list", "read", "write"):
            with self.subTest(action=action):
                before = self.worker.snapshot()
                payload = {**minimal_payload(action), "path": "fixture-worker-denied"}
                status, body = self.post(payload)
                self.assertEqual(status, 422, body)
                self.assertIs(body["ok"], False)
                self.assertEqual(body["error"], "Fixture worker rejected path")
                self.assertEqual(self.worker.snapshot(), before + [payload])

    def test_read_valid_arguments(self):
        self.assert_dispatched(minimal_payload("read"))
        self.assert_dispatched({"action": "read", "project": "fixture", "path": "docs/readme.md", "environment": "dev"})

    def test_write_valid_arguments(self):
        self.assert_dispatched(minimal_payload("write"))
        self.assert_dispatched({"action": "write", "project": "fixture", "path": "docs/new.txt", "content": "", "encoding": "utf-8", "create": True, "environment": "dev"})
        self.assert_dispatched({"action": "write", "path": "existing.txt", "content": "updated", "expected_sha256": FIXTURE_SHA256})
        self.assert_dispatched({"action": "write", "project": "fixture", "path": "docs/image.bin", "content": "YQ==", "encoding": "base64", "expected_sha256": FIXTURE_SHA256, "create": False, "environment": "dev"})

    def test_read_rejects_invalid_arguments(self):
        invalid = [
            {"action": "read"},
            *({"action": "read", "path": value} for value in (None, "", 1, True, [], {})),
            *({**minimal_payload("read"), key: value} for key, value in (("project", None), ("project", 1), ("environment", 1), ("unknown", True), ("content", "unexpected"), ("create", True), ("expected_sha256", FIXTURE_SHA256), ("encoding", "utf-8"))),
        ]
        for payload in invalid:
            with self.subTest(payload=payload):
                self.assert_rejected(payload, 400, "Invalid tool arguments")

    def test_write_rejects_invalid_arguments(self):
        fixture = minimal_payload("write")
        existing = {"action": "write", "path": "existing.txt", "content": "updated", "expected_sha256": FIXTURE_SHA256}
        invalid = [
            {"action": "write"},
            {"action": "write", "path": "fixture.txt", "create": True},
            {"action": "write", "content": "x", "create": True},
            *({**fixture, "path": value} for value in (None, "", 1, True, [], {})),
            *({**fixture, "content": value} for value in (None, 1, True, [], {})),
            *({**fixture, "create": value} for value in (None, "true", 1, 0, False)),
            *({**fixture, "encoding": value} for value in (None, 1, True, "UTF-8", "hex", "")),
            *({**fixture, key: value} for key, value in (("project", None), ("project", False), ("environment", 1), ("unknown", True))),
            {"action": "write", "path": "existing.txt", "content": "new"},
            {**fixture, "expected_sha256": FIXTURE_SHA256},
            *({**existing, "expected_sha256": value} for value in (None, True, 1, "", FIXTURE_SHA256[:-1], FIXTURE_SHA256 + "0", FIXTURE_SHA256.upper(), "z" * 64, FIXTURE_SHA256 + "\n")),
            {**existing, "create": True},
            {**existing, "create": "false"},
        ]
        for payload in invalid:
            with self.subTest(payload=payload):
                self.assert_rejected(payload, 400, "Invalid tool arguments")

    def test_read_write_disabled(self):
        for action in ("read", "write"):
            with self.subTest(action=action):
                self.tool(action)["x-bridge"]["enabled"] = False
                self.save_manifest()
                request = self.discover()
                self.assert_hidden(request, action)
                self.assertIn("list", request["actions"])
                self.assertIn("scan", request["actions"])
                self.assert_rejected(minimal_payload(action), 403, "Tool disabled for this transport")

    def test_read_write_missing_no_legacy_fallback(self):
        self.manifest["tools"] = [self.tool(name) for name in ("projects", "list")]
        self.save_manifest()
        for action in ("read", "write"):
            with self.subTest(action=action):
                self.assert_hidden(self.discover(), action)
                self.assert_rejected(minimal_payload(action), 403, "Tool unavailable")
        self.assert_dispatched({"action": "list"})
        self.assert_dispatched({"action": "scan", "path": "docs"})

    def test_read_write_not_permitted(self):
        for action in ("read", "write"):
            with self.subTest(action=action):
                self.instance["permissions"].remove(action)
                self.write_instance(self.instance)
                self.assert_hidden(self.discover(), action)
                self.assert_rejected(minimal_payload(action), 400, "Action is unavailable in this instance; consult discovery actions")

    def test_read_write_mcp_only(self):
        for action in ("read", "write"):
            with self.subTest(action=action):
                self.tool(action)["x-bridge"]["transports"] = ["mcp"]
                self.save_manifest()
                self.assert_hidden(self.discover(), action)
                self.assert_rejected(minimal_payload(action), 403, "Tool disabled for this transport")


if __name__ == "__main__":
    unittest.main(verbosity=2)
