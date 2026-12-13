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
