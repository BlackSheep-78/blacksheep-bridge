#!/usr/bin/env python3
"""AT-API-0045 isolated fixture harness.

Worker-only verification: python3 at45_fixture_harness.py --bridge-source /path/to/bridge --self-test
Exact REST case (requires PHP CLI and full source): ... --acceptance

All repositories, sockets, secrets and job receipts are ephemeral under a new
private temporary directory. This script never modifies the source checkout,
systemd, Apache, production services or existing Bridge configurations.
Run as an ordinary non-root user.
"""
from __future__ import annotations

import argparse
import contextlib
import json
import importlib.util
import os
from pathlib import Path
import secrets
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request

SCENARIOS = ("receipt", "auto_test", "installer_failure", "stale_commit",
             "no_installer", "test_failure")
PERMISSIONS = ["projects", "status", "pull", "test", "install"]
TERM_STATES = {"succeeded", "failed", "interrupted"}


def require(condition, detail):
    if not condition:
        raise RuntimeError(detail)


def private_environment(root: Path) -> dict[str, str]:
    home = root / "home"
    home.mkdir(mode=0o700)
    # No real test tokens, Git/SSH credentials, cloud credentials, or proxies inherited.
    return {"PATH": os.defpath + ":/usr/local/bin", "HOME": str(home),
            "LANG": "C.UTF-8", "PYTHONDONTWRITEBYTECODE": "1",
            "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": "/dev/null",
            "GIT_TERMINAL_PROMPT": "0", "GIT_ALLOW_PROTOCOL": "file",
            "NO_PROXY": "127.0.0.1"}


def git(repo: Path, env, *args) -> str:
    return subprocess.check_output(
        ["git", "-c", "core.hooksPath=/dev/null", "-c", "commit.gpgsign=false",
         "-C", str(repo), *args], env=env, text=True, timeout=30,
        stdin=subprocess.DEVNULL, stderr=subprocess.PIPE).strip()


def init_repo(repo: Path, remote: Path, env):
    repo.mkdir(parents=True, exist_ok=True)
    remote.mkdir(parents=True)
    git(remote, env, "init", "--bare")
    git(remote, env, "symbolic-ref", "HEAD", "refs/heads/main")
    git(repo, env, "init")
    git(repo, env, "symbolic-ref", "HEAD", "refs/heads/main")
    git(repo, env, "remote", "add", "origin", str(remote))


def commit(repo: Path, env, message: str) -> str:
    git(repo, env, "add", ".")
    git(repo, env, "-c", "user.name=Acceptance Fixture",
        "-c", "user.email=acceptance@example.invalid", "commit", "-m", message)
    return git(repo, env, "rev-parse", "HEAD")


def seed_case(projects: Path, remotes: Path, state: Path, scenario: str, env):
    project = "acceptance-fixture-at45-" + scenario.replace("_", "-")
    repo, remote = projects / project, remotes / (project + ".git")
    init_repo(repo, remote, env)
    (repo / ".gitignore").write_text("__pycache__/\n*.pyc\n", encoding="utf-8")
    (repo / "version.txt").write_text("1\n", encoding="utf-8")
    if scenario != "no_installer":
        exit_code = 19 if scenario == "installer_failure" else 0
        (repo / "install.sh").write_text(
            "#!/bin/bash\nset -eu\nprintf '%s\\n' 'AT45 fixture installer ran'\n"
            f"exit {exit_code}\n", encoding="utf-8")
        # A regular manifest exercises the fixed policy: an empty configured test
        # command list does NOT waive a repository-owned valid test manifest.
        tests = repo / "tests" / "unit"
        tests.mkdir(parents=True)
        for init in (tests.parent / "__init__.py", tests / "__init__.py"):
            init.write_text("", encoding="utf-8")
        result = "False" if scenario == "test_failure" else "True"
        (tests / "test_smoke.py").write_text(
            "import unittest\n\nclass Test(unittest.TestCase):\n"
            f"    def test_fixture(self):\n        self.assertTrue({result})\n",
            encoding="utf-8")
        (repo / "bridge-tests.json").write_text(json.dumps({
            "version": 1, "tests": ["tests/unit/test_smoke.py"]
        }) + "\n", encoding="utf-8")
    requested = commit(repo, env, f"AT45 {scenario}: seed")
    if scenario == "stale_commit":
        (repo / "version.txt").write_text("2\n", encoding="utf-8")
        require(commit(repo, env, "Advance checkout beyond requested commit") != requested,
                "Stale fixture did not advance")
    git(repo, env, "push", "-u", "origin", "main")
    entry = {"repository": str(repo), "origin": str(remote), "branch": "main",
             "test_commands": []}
    if scenario != "no_installer":
        entry["installer"] = "install.sh"
    details = {"project": project, "commit": requested, "state_dir": str(state)}
    return project, entry, details


def copy_source(source: Path, target: Path, full: bool):
    files = ("services/deploy_manager.py", "services/file_access.py",
             "services/repository_tests.py", "services/diagnostic_service.py")
    for rel in files:
        require((source / rel).is_file() and not (source / rel).is_symlink(),
                f"Missing regular reviewed Bridge source: {rel}")
    ignore = shutil.ignore_patterns("__pycache__", "*.pyc", ".git", "var", "reports")
    # Full acceptance needs REST entrypoint, manifest and exact original test.
    dirs = ("services", "public", "lib", "templates", "testing") if full else ("services",)
    for dirname in dirs:
        parent = source / dirname
        require(parent.is_dir() and not parent.is_symlink(),
                f"Missing source directory: {dirname}")
        # A reviewed copy, never symlink into an existing instance.
        for item in parent.rglob("*"):
            if item.is_symlink():
                raise RuntimeError(f"Refusing source symlink in {dirname}")
        shutil.copytree(parent, target / dirname, ignore=ignore)
    if full:
        for name in ("tools.manifest.json", "tools.manifest.schema.json"):
            file = source / name
            require(file.is_file() and not file.is_symlink(), f"Missing {name}")
            shutil.copyfile(file, target / name)


def request(sock, **fields):
    # Direct Registry fallback uses actual core worker logic when sockets are
    # unavailable in a restricted local executor. It does not claim transport.
    if callable(sock):
        try:
            return sock(fields)
        except Exception as exc:
            return {"ok": False, "error": str(exc)}
    with socket.socket(socket.AF_UNIX) as client:
        client.settimeout(4)
        client.connect(str(sock))
        client.sendall(json.dumps(fields).encode("utf-8") + b"\n")
        with client.makefile("rb") as stream:
            return json.loads(stream.readline())


def wait_job(sock, project, submission):
    require(submission.get("ok"), f"Submission failed: {submission.get('error')}")
    job_id = submission.get("job_id", "")
    require(len(job_id) == 32, "Invalid job id")
    deadline = time.monotonic() + 40
    while time.monotonic() < deadline:
        reply = request(sock, action="status", project=project, job_id=job_id)
        require(reply.get("ok"), f"Job status failed: {reply.get('error')}")
        job = reply["job"]
        require(job.get("project") == project, "Job belongs to a different project")
        if job["state"] in TERM_STATES:
            return job
        time.sleep(0.05)
    raise RuntimeError(f"Fixture job did not finish: {project}")


def receipt_path(case):
    return Path(case["state_dir"]) / ("tested-" + case["project"] + "-" +
                                      case["commit"] + ".json")


def seed_receipt(sock, cases):
    case = cases["receipt"]
    job = wait_job(sock, case["project"], request(
        sock, action="test", project=case["project"], commit=case["commit"]))
    require(job.get("state") == "succeeded", "Receipt fixture test failed")
    receipt = json.loads(receipt_path(case).read_text(encoding="utf-8"))
    require(receipt == {"commit": case["commit"], "passed": True, "job_id": job["job_id"]},
            "Seed must be an actual worker-generated receipt")


def check_worker(sock, cases):
    """Match the exact AT45 state/receipt assertions at the Unix socket boundary."""
    results = {}
    projects = request(sock, action="projects")
    registered = {p["project"]: p for p in projects["projects"]}
    for scenario, case in cases.items():
        project, requested = case["project"], case["commit"]
        actions = registered[project]["actions"]
        if scenario == "no_installer":
            require("install" not in actions, "No-installer fixture advertises install")
            reply = request(sock, action="install", project=project, commit=requested)
            require(reply.get("ok") is False, "Unconfigured installer was accepted")
            results[scenario] = "PASS"
            continue
        require("install" in actions, f"Installer fixture unavailable: {scenario}")
        for invalid in (None, "", requested[:12], "z" * 40):
            reply = request(sock, action="install", project=project, commit=invalid)
            require(reply.get("ok") is False, f"Invalid commit accepted: {scenario}")
        path = receipt_path(case)
        previous = path.read_bytes() if scenario == "receipt" else None
        if scenario == "auto_test":
            require(not path.exists(), "Auto-test fixture unexpectedly has a receipt")
        job = wait_job(sock, project, request(
            sock, action="install", project=project, commit=requested))
        require(job.get("action") == "install" and job.get("requested_commit") == requested,
                "Job is not pinned to the requested commit")
        if scenario in ("receipt", "auto_test"):
            require(job.get("state") == "succeeded" and job.get("commit") == requested
                    and job.get("installer_exit_code") == 0,
                    f"{scenario} installation failed: {job.get('error')}")
            record = json.loads(path.read_text(encoding="utf-8"))
            require(record.get("commit") == requested and record.get("passed") is True,
                    "Installation receipt missing or incorrect")
            if scenario == "receipt":
                require(path.read_bytes() == previous, "Existing valid receipt replaced")
            else:
                require(record.get("job_id") == job["job_id"],
                        "Automatic receipt is not owned by current install job")
        else:
            require(job.get("state") == "failed", f"{scenario} incorrectly succeeded")
            expected = {"installer_failure": "Installer failed",
                        "stale_commit": "commit changed",
                        "test_failure": "Instance tests failed"}[scenario]
            require(expected in job.get("error", ""), f"Unexpected error for {scenario}")
            if scenario == "installer_failure":
                require(isinstance(job.get("installer_exit_code"), int)
                        and job["installer_exit_code"] != 0,
                        "Installer failure exit code missing")
            else:
                require("installer_exit_code" not in job,
                        f"Installer ran despite {scenario}")
            require(job.get("health_check") != "passed", "Failed job passed health check")
        results[scenario] = "PASS"
    return results


@contextlib.contextmanager
def process(command, cwd, env, log):
    with log.open("wb") as stream:
        child = subprocess.Popen(command, cwd=cwd, env=env,
                                 stdin=subprocess.DEVNULL, stdout=stream,
                                 stderr=subprocess.STDOUT, start_new_session=True)
        try:
            yield child
        finally:
            if child.poll() is None:
                os.killpg(child.pid, signal.SIGTERM)
                try:
                    child.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    os.killpg(child.pid, signal.SIGKILL)
                    child.wait()


def wait_until(predicate, child, label):
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        require(child.poll() is None, f"{label} exited unexpectedly")
        try:
            if predicate():
                return
        except (OSError, ValueError):
            pass
        time.sleep(0.05)
    raise RuntimeError(f"{label} not ready")


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def can_use_unix_socket():
    try:
        with socket.socket(socket.AF_UNIX):
            return True
    except PermissionError:
        return False


@contextlib.contextmanager
def isolated_environment(env):
    previous = dict(os.environ)
    try:
        os.environ.clear()
        os.environ.update(env)
        yield
    finally:
        os.environ.clear()
        os.environ.update(previous)


def registry_self_test(bridge, config, state, cases, env):
    """Call the actual reviewed Registry/Manager implementation; no test stubs."""
    with isolated_environment(env):
        location = bridge / "services/deploy_manager.py"
        spec = importlib.util.spec_from_file_location("at45_isolated_deploy_manager", location)
        require(spec is not None and spec.loader is not None, "Cannot load worker source")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        registry = module.Registry(config, state)
        seed_receipt(registry.request, cases)
        return check_worker(registry.request, cases)


def run(source, acceptance):
    with tempfile.TemporaryDirectory(prefix="at45-") as raw, contextlib.ExitStack() as stack:
        root = Path(raw).resolve()
        os.chmod(root, 0o700)
        env = private_environment(root)
        projects, remotes = root / "projects", root / "remotes"
        projects.mkdir()
        remotes.mkdir()
        bridge = projects / "blacksheep-bridge"
        init_repo(bridge, remotes / "bridge.git", env)
        copy_source(source, bridge, acceptance)
        (bridge / ".gitignore").write_text("var/\n__pycache__/\n*.pyc\ntesting/reports/\n",
                                           encoding="utf-8")
        commit(bridge, env, "Verified Bridge source snapshot for isolated AT45")
        config_dir = bridge / "var" / "config"
        state = bridge / "var" / "jobs"
        socket_dir = bridge / "var" / "run" / "deploy"
        diag_dir = bridge / "var" / "run" / "diagnostic"
        for path in (config_dir, state, socket_dir, diag_dir):
            path.mkdir(parents=True, mode=0o700)
        secrets_root = root / "secrets"
        token_dir = secrets_root / "blacksheep-bridge"
        token_dir.mkdir(parents=True, mode=0o700)
        token = secrets.token_urlsafe(40)
        token_file = token_dir / "token"
        token_file.write_text(token, encoding="utf-8")
        token_file.chmod(0o600)
        entries = {"blacksheep-bridge": {
            "repository": str(bridge), "origin": str(remotes / "bridge.git"), "branch": "main",
            "test_commands": []}}
        cases = {}
        for scenario in SCENARIOS:
            project, entry, details = seed_case(projects, remotes, state, scenario, env)
            entries[project], cases[scenario] = entry, details
        use_socket = can_use_unix_socket()
        if acceptance:
            require(use_socket, "Exact acceptance requires Unix socket access")
        port = free_port() if acceptance else 9
        url = f"http://127.0.0.1:{port}"
        config = {
            "schema_version": 4, "environment": "test", "profile": "authoring",
            "application_root": str(bridge), "project_root": str(projects),
            "api_url": url, "secrets_root": str(secrets_root),
            "permissions": PERMISSIONS, "auto_test_install": True,
            "allow_http_deployment": True, "allow_diagnostic_commands": False,
            "projects": entries,
        }
        config_path = config_dir / "instance.json"
        config_path.write_text(json.dumps(config), encoding="utf-8")
        config_path.chmod(0o600)
        if not use_socket:
            return {"scope": "actual Bridge Registry/Manager (local sockets unavailable; not REST)",
                    "scenarios": registry_self_test(bridge, config, state, cases, env)}
        worker_sock = socket_dir / "deploy.sock"
        deploy = stack.enter_context(process(
            [sys.executable, "-u", str(bridge / "services/deploy_manager.py"),
             "--config", str(config_path)], bridge, env, root / "worker.log"))
        wait_until(lambda: request(worker_sock, action="projects").get("environment") == "test",
                   deploy, "Isolated worker")
        seed_receipt(worker_sock, cases)
        if not acceptance:
            return {"scope": "actual Bridge worker Unix socket (not REST)",
                    "scenarios": check_worker(worker_sock, cases)}
        require(shutil.which("php"), "PHP CLI is required for exact acceptance mode")
        diagnostic = stack.enter_context(process(
            [sys.executable, "-u", str(bridge / "services/diagnostic_service.py"),
             "--config", str(config_path)], bridge, env, root / "diagnostic.log"))
        wait_until(lambda: (diag_dir / "bridge.sock").exists(), diagnostic, "Diagnostic worker")
        php = stack.enter_context(process(
            [shutil.which("php"), "-S", f"127.0.0.1:{port}", "-t", str(bridge / "public")],
            bridge, env, root / "php.log"))
        def discovered():
            with urllib.request.urlopen(url, timeout=1) as response:
                return json.load(response).get("environment") == "test"
        wait_until(discovered, php, "Loopback PHP endpoint")
        test_env = dict(env, BRIDGE_TEST_TOKEN=token, BRIDGE_TEST_ALLOW_FIXTURES="1",
                        BRIDGE_TEST_INSTALL_PROJECTS=json.dumps(cases))
        completed = subprocess.run(
            [sys.executable, str(bridge / "testing/play.py"), "--playbook", "acceptance",
             "--test", "AT-API-0045", "--host", "dev", "--url", url],
            cwd=bridge, env=test_env, stdin=subprocess.DEVNULL, timeout=300,
            capture_output=True, text=True)
        # Token never printed, even by unforeseen failures in a runner.
        print(completed.stdout.replace(token, "[REDACTED]"))
        if completed.stderr:
            print(completed.stderr.replace(token, "[REDACTED]"), file=sys.stderr)
        require(completed.returncode == 0,
                f"Exact acceptance runner exited {completed.returncode}")
        reports = list((bridge / "testing/reports").glob("run-*.json"))
        require(len(reports) == 1, "Expected one isolated acceptance report")
        report = json.loads(reports[0].read_text(encoding="utf-8"))
        tests = report.get("tests")
        require(isinstance(tests, list) and len(tests) == 1
                and tests[0].get("id") == "AT-API-0045"
                and tests[0].get("result") == "PASS"
                and report.get("terminal_status") == "COMPLETED",
                "Exact acceptance did not record an actual PASS")
        return {"scope": "exact AT-API-0045 over actual loopback PHP + Bridge worker",
                "acceptance_report": {"id": tests[0]["id"], "result": tests[0]["result"],
                    "duration_seconds": tests[0]["duration_seconds"]},
                "scenarios": {scenario: "PASS" for scenario in SCENARIOS}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bridge-source", required=True, type=Path)
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--self-test", action="store_true")
    modes.add_argument("--acceptance", action="store_true")
    args = parser.parse_args()
    require(os.geteuid() != 0, "Run this disposable harness as a non-root user")
    source = args.bridge_source.resolve(strict=True)
    require(source.is_dir(), "Bridge source must be a readable directory")
    if args.acceptance:
        require(shutil.which("php"), "PHP CLI required; use --self-test for worker-only mode")
    print(json.dumps(run(source, args.acceptance), indent=2))


if __name__ == "__main__":
    main()
