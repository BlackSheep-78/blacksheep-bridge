#!/usr/bin/env python3
"""Run repository-owned DEV tasks; --dry-run lists them without writes."""
import argparse
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
VERIFY = ROOT / "scripts" / "verify-infrastructure.py"
MANIFEST = ROOT / "rules" / "repositories.manifest.json"
DEV_ROOT = Path("/srv/dev").resolve()

def repositories():
    data = json.loads(MANIFEST.read_text(encoding="utf-8"))
    for repo in data["projects"]:
        env = repo.get("environments", {}).get("dev", {})
        if repo.get("status") != "managed" or not env.get("enabled"):
            continue
        if repo["name"] == "blacksheep-core":
            continue  # Never recursively invoke Core.
        path = Path(env["path"]).resolve()
        try:
            path.relative_to(DEV_ROOT)
        except ValueError:
            yield repo["name"], None, "DEV path outside allowed root"
            continue
        yield repo["name"], path, None

def run_command(command, cwd, timeout):
    try:
        result = subprocess.run(command, cwd=cwd, text=True, capture_output=True,
                                timeout=timeout, check=False)
        return {"status": "PASS" if result.returncode == 0 else "FAIL",
                "exit_code": result.returncode,
                "stdout": result.stdout[-20000:], "stderr": result.stderr[-10000:]}
    except subprocess.TimeoutExpired:
        return {"status": "FAIL", "detail": "Timeout after %s seconds" % timeout}
    except OSError as exc:
        return {"status": "FAIL", "detail": str(exc)}

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--list", action="store_true")
    parser.add_argument("--dry-run", action="store_true", help="Display main playbook tasks without executing")
    parser.add_argument("--all", action="store_true")
    parser.add_argument("--test", choices=["infrastructure", "repositories"])
    parser.add_argument("--project", help="Limit checks to one managed repository")
    parser.add_argument("--report", choices=["text", "json"], default="text")
    parser.add_argument("--timeout", type=int, default=120)
    args = parser.parse_args()
    if args.timeout < 1 or args.timeout > 600:
        parser.error("--timeout must be between 1 and 600")
    if args.dry_run or args.all:
        playbook_path = ROOT / "playbooks" / "main.playbook.json"
        try:
            playbook = json.loads(playbook_path.read_text(encoding="utf-8"))
            tasks = playbook["tasks"]
            if not isinstance(tasks, list) or not all(isinstance(t, dict) and t.get("id") and t.get("title") and t.get("script") for t in tasks):
                raise ValueError("Invalid playbook tasks")
        except (OSError, ValueError, KeyError, TypeError) as exc:
            print("Cannot load main playbook: {}".format(exc), file=sys.stderr)
            return 1
        print("BLACK SHEEP CORE - {}".format("DRY RUN" if args.dry_run else "RUN ALL"))
        print("Playbook: {}".format(playbook_path.relative_to(ROOT)))
        failures = 0
        failed_details = []
        for index, task in enumerate(tasks, 1):
            script = ROOT / task["script"]
            if script.parent != ROOT / "tasks" or script.suffix != ".py":
                print("[{:02d}] {} [FAIL: invalid task path]".format(index, task["id"]))
                failed_details.append((task["id"], "invalid task path"))
                failures += 1
                continue
            if args.dry_run:
                print("[{:02d}] {} - {} [DRY RUN]".format(index, task["id"], task["title"]))
                continue
            if not script.is_file():
                print("[{:02d}] {} [FAIL: missing script]".format(index, task["id"]))
                failed_details.append((task["id"], "missing script"))
                failures += 1
                continue
            result = run_command([sys.executable, str(script)], ROOT, args.timeout)
            print("[{:02d}] {} [{}]".format(index, task["id"], result["status"]))
            if result.get("stdout"):
                print(result["stdout"])
            if result.get("stderr"):
                print(result["stderr"])
            if result.get("detail"):
                print(result["detail"])
            if result["status"] == "FAIL":
                failures += 1
                errors = [line.strip() for line in result.get("stdout", "").splitlines()
                          if line.startswith(("FAIL ", "[FAIL]"))]
                stderr = [line.strip() for line in result.get("stderr", "").splitlines() if line.strip()]
                details = ([result["detail"]] if result.get("detail") else []) + stderr[-2:] + errors[:3]
                if not details:
                    details = ["exit code {}".format(result.get("exit_code", "unknown"))]
                failed_details.append((task["id"], " | ".join(details)[:600]))
        if failed_details:
            print("FAILED TASK DETAILS")
            for task_id, detail in failed_details:
                print("{}: {}".format(task_id, detail))
        print("Total: {} tasks | Executed: {} | Failed: {}".format(len(tasks), 0 if args.dry_run else len(tasks), failures))
        return 1 if failures else 0
    if args.list:
        print("infrastructure - repository/folder/file manifest verification")
        print("repositories - run each managed DEV repository's play.py")
        return 0
    results = []
    if args.test in (None, "infrastructure"):
        cmd = [sys.executable, str(VERIFY), "--report", "json"]
        if args.project:
            cmd += ["--project", args.project]
        results.append({"suite": "infrastructure", **run_command(cmd, ROOT, args.timeout)})
    if args.test in (None, "repositories"):
        selected = False
        for name, path, error in repositories():
            if args.project and args.project not in (name, (name[len("blacksheep-"):] if name.startswith("blacksheep-") else name)):
                continue
            selected = True
            if error:
                result = {"status": "FAIL", "detail": error}
            elif not (path / "play.py").is_file():
                result = {"status": "SKIP", "detail": "No play.py yet"}
            else:
                result = run_command([sys.executable, str(path / "play.py"), "--all", "--report", "json"],
                                     path, args.timeout)
            results.append({"suite": "repositories", "project": name, **result})
        if args.project and not selected and args.test == "repositories":
            results.append({"suite": "repositories", "project": args.project,
                            "status": "FAIL", "detail": "No matching managed DEV repository"})
    if args.report == "json":
        print(json.dumps({"results": results}, indent=2))
    else:
        for item in results:
            print("{status:4} {suite} {project} {detail}".format(
                status=item["status"], suite=item["suite"],
                project=item.get("project", ""), detail=item.get("detail", "")))
            if item.get("stdout"):
                print(item["stdout"])
            if item.get("stderr"):
                print(item["stderr"], file=sys.stderr)
    return 1 if any(r["status"] == "FAIL" for r in results) else 0

if __name__ == "__main__":
    sys.exit(main())
