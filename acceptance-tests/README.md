# API acceptance tests

Run against an explicitly selected, bootstrapped Bridge instance:

```sh
python3 acceptance-tests/run.py --environment development --url https://YOUR-HOST/
python3 acceptance-tests/run.py --environment development --url https://YOUR-HOST/ --case AT-API-0001
```

Alternatively set BRIDGE_BASE_URL. Python 3 standard library only; no packages or tokens required. No default live URL. Requests do not write files, run commands, pull, install or deploy. Redirects fail rather than silently testing a different endpoint. A working schema-4 instance configuration and token file are preconditions; 503 means the instance needs attention, not a skipped test.

| Permanent ID | Behaviour | Expected |
| --- | --- | --- |
| AT-API-0001 | GET endpoint discovery | 200, JSON, ok=true, API identity and request list |
| AT-API-0002 | GET ?test=php | 200, JSON, PHP service identity |
| AT-API-0003 | Unknown diagnostic name | 400, JSON error |
| AT-API-0004 | Invalid view | 400, JSON error |
| AT-API-0005 | POST echo without token | 401, JSON error |
| AT-API-0006 | PUT endpoint | 405, JSON error |

IDs appear in executable test names; never renumber or reuse them. Allocate the next ID for a new behaviour. Keep this table and assertions together in the same commit. Change expectations only for an intentional contract change. Existing test_deploy.py and test_files.py remain separate worker tests.

Runner exits 0 only when all selected cases pass; errors and assertion failures exit 1. Invalid configuration exits 2. Run against the same deployed commit being assessed and record its full commit hash with CI output. These files do not configure CI or deploy anything.

Validation at creation: Python syntax, CLI handling and six-case discovery checked locally. Real HTTP acceptance checks have not yet been run against an instance; no pass claim is made for deployment.

## Run history

Every completed suite run saves a unique JSON summary under `~/.local/state/blacksheep-bridge/acceptance-results/summaries/` and a detailed report under `~/.local/state/blacksheep-bridge/acceptance-results/details/`. Summaries are retained indefinitely. Detailed reports retain the latest 20 runs per environment and exact endpoint; override with `--keep-details`. Use `--results-dir` to select durable storage outside the checkout. The default is outside the Git checkout; do not commit generated reports. No automatic backup or CI upload is configured.

`--environment` is required. `--deployed-commit` accepts a verified full server commit hash; without it the report explicitly records null (unknown), never guesses from the runner checkout. Each test records passed, failed (assertion), or error (e.g. connection/JSON error), duration, previous outcome and a regression marker when the previous outcome was passed. Previous outcomes are matched only within the same environment and endpoint. Detailed exceptions are in bounded detailed reports; summaries retain error type without traceback.

History starts at the first run; no earlier results are fabricated. Interrupted processes may not produce a report. A history write failure makes the command fail. Retention and pass-to-fail transitions were verified locally with synthetic results; this is not evidence that the remote API passes.

## Playbook execution (recommended)

From the repository folder on Windows:

```sh
py -3 acceptance-tests/play.py
```

This loads `all-tests.json`, selects every API acceptance test discovered in `run.py`, and uses the real host addresses in `inventory.json`. No URL needs to be typed. Newly added Acceptance test methods are included automatically. This means all API acceptance cases, not the separate worker unit tests or the local execution-layer checks.

The inventory contains dev and live addresses taken from `docs/MIGRATION.md` on 13 December 2026. Their current public reachability has not been verified. The all-tests playbook targets all inventory hosts; live/production hosts are explicitly excluded unless you add `--include-live`:

```sh
py -3 acceptance-tests/play.py --include-live
```

On Linux use `python3` instead of `py -3`. Select a different JSON playbook with `--playbook PATH`. A playbook sets `hosts` to `"all"` or a list of inventory names, `tests` to `"all"` or a list of stable IDs, `timeout_seconds` and `keep_details`. Its inventory path resolves relative to that playbook file. Inventory environments are dev, development, test, staging, live or production; live and production require the explicit flag. Credentials are not stored or sent by this suite. URLs cannot contain credentials, query strings or fragments.

Each host runs sequentially. Assertion failures and request errors are recorded and execution continues to the next host. Invalid configuration is rejected before making requests. Exit 0 means every executed host passed and its reports saved; exit 1 means a host failed or its report could not be saved; exit 2 means invalid configuration or an execution-layer error. Excluded live hosts are listed, not reported as passing. Terminal output shows one counts line per host without long tracebacks. Details remain available in the retained JSON files.

Per-host history uses the same environment-and-endpoint scope as direct execution. Combined small summaries are retained indefinitely under `playbooks/` beside `summaries/` and `details/`. `--results-dir` changes the shared durable destination. `deployed_commit` is null until a verified full server hash is supplied in the inventory; the runner never substitutes its own checkout version. Historical configuration/connection errors are retained as genuine runs, not erased to create a passing baseline.

Nine local execution-layer checks passed: all six API cases against a local fixture, explicit live inclusion, host/test selection, continuation after an unreachable host, invalid hosts/IDs/options, placeholder rejection, regression history and retention. Run these checks with:

```sh
py -3 -m unittest discover -s acceptance-tests -p test_playbook.py -v
```

These local checks do not contact the public inventory hosts. No actual development/live acceptance result is claimed, and no Git commit, push or deployment was performed by adding this layer.
