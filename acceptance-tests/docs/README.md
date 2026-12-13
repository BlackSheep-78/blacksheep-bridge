# Bridge tests

[TESTS.md](TESTS.md) is the authoritative test catalog. It owns the AT-API and VFY IDs, descriptions, execution types, implementation status, deployment evidence and remaining work. Update that catalog alongside test code; passing local verification does not establish deployed acceptance.

## Run

Documentation is grouped under `acceptance-tests/docs/`. Run these commands from the repository root in a complete Linux checkout:

```sh
python3 acceptance-tests/play.py --group dev
```

This command reads all-tests.json, runs every local VFY check, then attempts all 50 AT-API cases against dev. Both stages use the result table. It continues to the AT-API stage even if verification fails. Missing fixture prerequisites remain explicit failures.

Preview all selected dev cases without contacting a host:

```sh
python3 acceptance-tests/play.py --group dev --dry-run
```

`--group dev` selects all 50 AT-API cases for dev; many require prepared disposable fixtures. `--group live --include-live` selects live explicitly. Execution location and target endpoint are independent; local component assertions use local source. See [the catalog](TESTS.md) for prerequisites and limitations before running a full group.

## Files

| File | Purpose |
| --- | --- |
| docs/TESTS.md | Authoritative catalog and progress |
| run.py | AT-API case implementations and single-case runner |
| test_playbook.py | VFY local component/integration checks |
| play.py | Group selection, verification execution and result tables |
| history.py | Token redaction and persistent reports |
| all-tests.json | Group recipes |
| inventory.json | Target aliases and endpoints; no secrets |

Server-local token loading requires the target to match the local instance configuration. Explicit environment tokens take priority. Tokens are redacted from runner output and saved reports. Results live outside the checkout under ~/.local/state/blacksheep-bridge/acceptance-results. Full setup, evidence and retention details are in TESTS.md.


## Run a playbook through the Bridge API

In the authoring profile, submit an authenticated POST to the Bridge instance:

```json
{
  "action": "test",
  "project": "blacksheep-bridge",
  "suite": "acceptance",
  "playbook": "acceptance-tests/all-tests.json",
  "group": "dev"
}
```

This launches `play.py` with the selected JSON playbook and named group. Tests,
verification checks, and hosts are selected by that playbook; the API keeps no
separate test list. Omit `group` to use the playbook's default. Playbooks must be
existing repository-relative JSON files inside `acceptance-tests`; symlinks and
arbitrary shell commands are rejected. Set `include_live: true` explicitly to
include live hosts selected by the playbook. Set `dry_run: true` to inspect the
selection without contacting hosts or executing tests.

The response contains a `job_id`. Poll using:

```json
{"action":"status","project":"blacksheep-bridge","job_id":"JOB_ID"}
```

Status includes `queued`, `running`, `succeeded`, `failed`, or `interrupted`,
plus a bounded `log_tail`. Completed runs include the combined `results`, bounded
per-case `reports`, and local `verification` results. A failed suite preserves
its results. API access remains available while the acceptance runner calls
Bridge. Only one acceptance run can execute at a time. Runs have a one-hour
limit; worker restart marks an unfinished job interrupted. Acceptance success
does not create an installation approval receipt. Existing `test` requests
without `suite: acceptance` retain their internal-check behavior and require an
exact commit hash.

Installing this feature on an older worker requires one manual bootstrap. After
that, API `install` jobs that change worker code hand off to an independent
systemd updater. It runs the existing instance bootstrap, restarts the worker,
checks its environment and loaded commit, and finishes the original job. Poll
that same job ID across the restart; connection failures during the restart can
be retried. Failed or interrupted updates remain visible in job status. The
usual exact-commit internal-test receipt is still required before installation.
A pull alone does not install or restart the worker.
