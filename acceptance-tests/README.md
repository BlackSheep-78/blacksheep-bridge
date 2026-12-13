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
