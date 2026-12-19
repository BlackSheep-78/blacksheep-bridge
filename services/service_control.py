"""Restricted DEV service control. Only the fixed deployment unit is permitted."""
import subprocess
import sys

DEV_UNITS = frozenset({"blacksheep-deploy-dev.service"})
ACTIONS = frozenset({"start", "stop", "restart", "status"})

def execute(action, unit, *, runner=subprocess.run):
    if action not in ACTIONS or unit not in DEV_UNITS:
        raise ValueError("Unsupported DEV service action or unit")
    if action == "restart":
        script = (
            "import subprocess,time;"
            "time.sleep(3);"
            "subprocess.run(['/usr/bin/systemctl','restart',"
            "'blacksheep-deploy-dev.service'],"
            "stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,"
            "stderr=subprocess.DEVNULL,timeout=30,check=False)"
        )
        child = subprocess.Popen(
            [sys.executable, "-c", script],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL, close_fds=True, start_new_session=True,
        )
        return {"action": action, "unit": unit, "exit_code": 0,
                "restart_scheduled": True, "restart_verified": False,
                "scheduler_pid": child.pid, "stdout": "", "stderr": ""}
    verb = "is-active" if action == "status" else action
    result = runner(
        ["/usr/bin/systemctl", verb, unit],
        stdin=subprocess.DEVNULL, capture_output=True, text=True,
        timeout=30, check=False,
    )
    response = {"action": action, "unit": unit, "exit_code": result.returncode,
                "stdout": result.stdout[:2000], "stderr": result.stderr[:2000]}
    if action == "status" and result.returncode == 0:
        details = runner(
            ["/usr/bin/systemctl", "show", unit,
             "--property=MainPID", "--property=InvocationID",
             "--property=ActiveEnterTimestampMonotonic"],
            stdin=subprocess.DEVNULL, capture_output=True, text=True,
            timeout=10, check=False,
        )
        if details.returncode == 0:
            for line in details.stdout.splitlines():
                if "=" in line:
                    key, value = line.split("=", 1)
                    if key in {"MainPID", "InvocationID", "ActiveEnterTimestampMonotonic"}:
                        response[key] = value
    return response
