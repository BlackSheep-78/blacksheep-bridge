"""Validate repository-owned test suites without arbitrary shell commands."""
import json
import re
from pathlib import Path

MANIFEST = "bridge-tests.json"
_ALLOWED = re.compile(r"tests/(?:unit|integration|acceptance)/test_[a-zA-Z0-9_]+\.py\Z")


def approved_test_commands(repository, manifest=MANIFEST):
    root = Path(repository).resolve(strict=True)
    path = root / manifest
    if path.is_symlink() or not path.is_file():
        raise ValueError("Missing regular repository test manifest")
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or set(data) != {"version", "tests"} or data["version"] != 1:
        raise ValueError("Unsupported test manifest")
    tests = data["tests"]
    if not isinstance(tests, list) or not tests or len(tests) > 100:
        raise ValueError("Expected 1..100 approved tests")
    commands = []
    for name in tests:
        if not isinstance(name, str) or not _ALLOWED.fullmatch(name):
            raise ValueError("Invalid test path")
        target = root / name
        if target.is_symlink() or not target.is_file() or root not in target.resolve().parents:
            raise ValueError("Test file missing or unsafe")
        if name == "tests/acceptance/test_https.py":
            commands.append(["/usr/bin/python3", name, "--host", "storm.blacksheep-node-c04fe.com", "--loopback"])
        else:
            commands.append(["/usr/bin/python3", "-m", "unittest", "-q", name[:-3].replace("/", ".")])
    if len(set(tests)) != len(tests):
        raise ValueError("Duplicate test")
    return commands
