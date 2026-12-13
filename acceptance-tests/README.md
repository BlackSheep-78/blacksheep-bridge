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

## Groups, recipes and multiple hosts

Run from the repository folder in Windows Git Bash (Linux: replace `py -3` with `python3`):

```sh
py -3 acceptance-tests/play.py --group dev
py -3 acceptance-tests/play.py --group all --include-live
py -3 acceptance-tests/play.py --group mixed --include-live
py -3 acceptance-tests/play.py --group all --include-live --dry-run
```

`inventory.json` is the expandable host registry. It starts with dev and live over HTTP. Add additional named hosts there. `all` automatically includes new hosts and newly discovered API tests. Live/production hosts require `--include-live`; excluded hosts are listed and never counted as passing. Current six cases check discovery, health and rejection responses and send no credentials or deployment operation.

`all-tests.json` defines schema-version-2 typed entity groups and execution recipes:

- `groups.hosts`: lists of inventory host IDs, `@other-group` references, or `"all"`.
- `groups.tests`: lists of permanent test IDs, `@other-group` references, or `"all"`.
- `recipes`: named lists of selections. Each selection pairs `hosts` with `tests`, expanding their Cartesian product. A `{ "group": "recipe-name" }` entry includes another recipe.
- Each recipe can contain different selections: all tests on dev and only health tests on live, for example. It does not force the same tests onto every host.
- Duplicate host/test pairs execute once. Unknown references and selected cyclic groups/recipes fail before HTTP requests. Configuration is resolved before live exclusions.

Examples shipped: `dev`, `live`, `all`, `mixed` (six tests on dev, three on live), and `combined` (includes dev and mixed with duplicates removed). `--group` chooses the recipe; `default_group` is all. Without `--include-live`, the default runs dev only. `--dry-run` prints the execution table without requests or reports. `--playbook PATH` chooses another configuration; its inventory path resolves relative to that file. Schema-version-1 playbooks remain supported.

One fresh `run_id` identifies a whole recipe execution. The combined report, each per-host report and each test result carry it. Test rows also carry `host_id` and permanent `test_id`. Each host report has a separate `report_id` for unique filenames, preventing collisions when several hosts share an endpoint. Every execution gets a new ID, even for the same recipe. Combined reports preserve the expanded execution table; historical runs do not depend on later group edits.

Summaries remain under `summaries/`, bounded details under `details/`, combined reports under `playbooks/` in the durable results directory described above. `--results-dir PATH` overrides the destination. History and regression matching remain scoped to environment and endpoint. Combined and per-host summaries are retained indefinitely. Detailed reports retain the latest configured count per environment/endpoint. No backup is configured. Interrupted processes may leave partial host reports without a completed combined report.

Hosts execute sequentially; failures continue to subsequent hosts. Exit 0 means executed tests passed and reports saved; exit 1 indicates test/report failure; exit 2 indicates invalid configuration/execution error. A verified full deployed commit can be supplied per host in inventory; otherwise it stays unknown. No deployment or Git action is performed by the runner.

Local verification: 13 execution-layer tests passed using local HTTP fixtures, including mixed selections, nested groups, duplicate removal, cycles, future hosts, shared run IDs, dry-run, failure continuation, history and retention. These are separate from the six API acceptance cases. This update has not run against public dev/live hosts.

```sh
py -3 -m unittest discover -s acceptance-tests -p test_playbook.py -v
```
