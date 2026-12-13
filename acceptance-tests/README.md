# API acceptance tests

Run against an explicitly selected, bootstrapped Bridge instance:

```sh
python3 acceptance-tests/run.py --environment development --url https://YOUR-HOST/
python3 acceptance-tests/run.py --environment development --url https://YOUR-HOST/ --case AT-API-0001
```

Alternatively set BRIDGE_BASE_URL. Python 3 standard library only; no packages required. Authenticated cases require a runtime token. No default live URL. Discovery/validation cases are read-only; authenticated command cases run fixed diagnostics. Filesystem cases create isolated fixture files only when explicitly enabled. Git fixture cases can commit changes inside the explicitly selected disposable repository; push cases publish only the explicitly selected disposable fixture repository. Explicitly enabled fixture cases 43, 45–47 and 50 may pull or install code only in selected disposable projects; do not point them at application repositories. Redirects fail rather than silently testing a different endpoint. A working schema-4 instance configuration and token file are preconditions; 503 means the instance needs attention, not a skipped test.

## Acceptance coverage checklist

**50 scenarios: 50 implemented, 0 to implement.** Checked means executable acceptance assertions exist; it does not mean every source behavior or deployed host has been verified. Tests 7–39, 41–47 and 49–50 were checked against local HTTP fixtures with simulated jobs/Git observations. Tests 40 and 48 additionally exercise local worker code; test 40 uses real temporary Git repositories. Real-instance verification beyond tests 1–6 remains pending. Tests 1–6 passed on dev and live on 13 December 2026; the exact deployed commits were not supplied. The 45 local runner checks are separate from the 50 acceptance scenarios.

This is the proposed coverage inventory based on the current API source and documentation, not a recovered copy of the earlier twenty-test discussion. Each scenario may need several boundary or negative examples. IDs remain permanent. Cases marked for contract confirmation need exact expectations settled before implementation. Authenticated cases take tokens at runtime; mutating and failure-injection cases use disposable projects or isolated instances.

- [x] **AT-API-0001 — GET endpoint discovery**. Expected: 200, JSON, ok=true, API identity and request list. Target: dev and live.
- [x] **AT-API-0002 — GET ?test=php**. Expected: 200, JSON, PHP service identity. Target: dev and live.
- [x] **AT-API-0003 — Unknown diagnostic name**. Expected: 400, JSON error. Target: dev and live.
- [x] **AT-API-0004 — Invalid view**. Expected: 400, JSON error. Target: dev and live.
- [x] **AT-API-0005 — POST echo without token**. Expected: 401, JSON error. Target: dev and live.
- [x] **AT-API-0006 — PUT endpoint**. Expected: 405, JSON error. Target: dev and live.
- [x] **AT-API-0007 — Socket diagnostic**. Expected: 200; confirms socket connection without claiming a Python response. Target: Both.
- [x] **AT-API-0008 — Full-chain diagnostic**. Expected: 200; Python identity, matching message and verified request trace. Target: Both.
- [x] **AT-API-0009 — Ping diagnostic**. Expected: 200; valid Python response and matching message. Target: Both.
- [x] **AT-API-0010 — Status diagnostic**. Expected: 200; valid Python service response. Target: Both.
- [x] **AT-API-0011 — GET echo diagnostic**. Expected: 200; echoes supplied message exactly. Target: Both.
- [x] **AT-API-0012 — HTML discovery view**. Expected: 200 text/html; readable discovery with escaped dynamic values. Target: Both.
- [x] **AT-API-0013 — JSON view and trace contract**. Expected: 200 JSON; correct host environment, endpoint, advertised capabilities and ordered observed trace. Target: Both.
- [x] **AT-API-0014 — Message boundaries and Unicode**. Expected: Empty and 1000-byte strings accepted; multibyte text preserved; over 1000 bytes rejected with 400. Target: Both.
- [x] **AT-API-0015 — Malformed diagnostic parameters**. Expected: Array/non-string test, view or message rejected with 400; no PHP crash. Target: Both.
- [x] **AT-API-0016 — Unsupported HTTP methods**. Expected: DELETE/PATCH/OPTIONS rejected with 405 and Allow header; HEAD rejected with 405 and no response body. Target: Both; HEAD rejects with 405 and no response body.
- [x] **AT-API-0017 — Invalid diagnostic token**. Expected: POST with wrong X-Bridge-Token rejected with 401; no operation executed. Target: Both.
- [x] **AT-API-0018 — Invalid management token**. Expected: Wrong X-Bridge-Deploy-Token rejected before worker execution; 401 when HTTP management enabled, 403 when transport policy blocks HTTP. Target: Both.
- [x] **AT-API-0019 — Authenticated echo**. Expected: Valid diagnostic token yields exact echoed message and Python identity. Target: Both; token.
- [x] **AT-API-0020 — Malformed POST JSON and fields**. Expected: Malformed JSON, missing/wrong-type message and unknown operation rejected with 400 after authentication. Target: Both; token.
- [x] **AT-API-0021 — Request size limits**. Expected: Authenticated diagnostic body above 8192 bytes and management body above 786432 bytes rejected with 413; boundary requests handled correctly. Target: Both; token.
- [x] **AT-API-0022 — Allowed fixed diagnostic commands**. Expected: Each advertised allowlisted command executes and returns its documented output/status; unavailable commands are denied with 403. Target: Both; token.
- [x] **AT-API-0023 — Command injection and live command denial**. Expected: Unlisted/injected commands rejected on dev; diagnostic commands denied with 403 on live; no injected side effect. Target: Both; token; isolated probe.
- [x] **AT-API-0024 — Project discovery**. Expected: Authenticated projects request returns this instance's registered projects, branches and supported actions; secrets excluded. Target: Both; token.
- [x] **AT-API-0025 — Management validation and permissions**. Expected: Unknown action/project, malformed fields and unavailable capabilities rejected; no job or mutation for invalid requests. Target: Both; token.
- [x] **AT-API-0026 — Folder listing and pagination**. Expected: Dev list returns expected entries; offset/limit pages have no gaps/duplicates; invalid bounds rejected. Target: Dev; token; fixture.
- [x] **AT-API-0027 — Recursive folder scan**. Expected: Dev scan returns expected nested paths and enforces 10000-entry/20-level bounds with explicit truncation/limit behavior. Target: Dev; token; fixture; limit response checked against source contract.
- [x] **AT-API-0028 — File read and version**. Expected: Dev read returns exact base64 bytes and matching SHA-256 for text, binary and empty files. Target: Dev; token; fixture.
- [x] **AT-API-0029 — Source search and pagination**. Expected: Dev search matches expected files/content; page boundaries and result limits handled without silent omission. Target: Dev; token; fixture.
- [x] **AT-API-0030 — Directory creation**. Expected: Dev mkdir creates requested directory; existing-path and invalid-parent behavior follows documented contract. Target: Dev; token; disposable fixture.
- [x] **AT-API-0031 — New file creation**. Expected: Dev write with create=true creates exact UTF-8/base64 content; existing file is not overwritten by create. Target: Dev; token; disposable fixture.
- [x] **AT-API-0032 — Versioned file update**. Expected: Matching expected_sha256 updates file atomically and returns verifiable new bytes/version. Target: Dev; token; disposable fixture.
- [x] **AT-API-0033 — Stale or missing write version**. Expected: Stale/missing expected_sha256 rejects existing-file write and preserves original bytes. Target: Dev; token; disposable fixture.
- [x] **AT-API-0034 — File payload and encoding limits**. Expected: 512 KiB file boundary, oversized content, malformed base64 and unsupported encoding handled explicitly without partial writes. Target: Dev; token; disposable fixture.
- [x] **AT-API-0035 — Path and credential protection**. Expected: Absolute/parent traversal, symlink/hardlink access, .git, var, secrets, .ssh and .env paths rejected across read/write/list/scan/search/mkdir. Target: Dev; token; isolated fixture.
- [x] **AT-API-0036 — Live filesystem denial**. Expected: All file read/list/scan/search/write/mkdir actions unavailable on deployment profile; no filesystem changes. Target: Live; token; isolated probe.
- [x] **AT-API-0037 — Git status**. Expected: Dev status identifies branch/HEAD, staged, unstaged and untracked paths for selected project. Target: Dev; token; disposable repo.
- [x] **AT-API-0038 — Git diff and review snapshot**. Expected: Explicit individual paths yield expected patch, expected_head and expected_snapshot; broad/invalid paths rejected. Target: Dev; token; disposable repo.
- [x] **AT-API-0039 — Scoped Git commit**. Expected: Exact reviewed paths, HEAD, snapshot and author produce async commit containing only intended changes. Target: Dev; token; disposable repo.
- [x] **AT-API-0040 — Git commit conflict protections**. Expected: Stale HEAD/snapshot, unexpected staging and changes during staging prevent commit; unrelated work preserved. Target: Dev; token; disposable repo.
- [x] **AT-API-0041 — Git push**. Expected: Expected HEAD pushes to configured origin/branch; poll job to success and verify remote commit. Target: Dev; token; disposable remote.
- [x] **AT-API-0042 — Git push failures and live authoring denial**. Expected: Stale HEAD/non-fast-forward/auth failure reported without force; live diff/commit/push/standalone-test denied. Target: Both; token; disposable repo/remote.
- [x] **AT-API-0043 — Git pull**. Expected: Clean selected project pulls intended branch/commit asynchronously; dirty/diverged/failing pull preserves work and reports failure. Target: Both profiles; disposable fixture only.
- [x] **AT-API-0044 — Standalone project test**. Expected: Dev tests exact requested commit; failure prevents a valid receipt; unsupported project/live action rejected. Target: Dev/live; token; disposable fixture.
- [x] **AT-API-0045 — Install and commit pinning**. Expected: Install requires full exact local commit and approved installer; Bridge test receipt respected or tests run internally; failure never reported as success. Target: Both profiles; disposable fixture only.
- [x] **AT-API-0046 — Async job lifecycle and lookup**. Expected: Submission yields job ID; poll queued/running/terminal state with correct project; unknown/malformed job IDs rejected. Target: Both; token; disposable fixture.
- [x] **AT-API-0047 — Per-instance and project isolation**. Expected: Dev/live jobs, roots, sockets and project data remain isolated; job/project identifiers cannot cross scopes. Target: Both; token; isolated fixture.
- [x] **AT-API-0048 — Failure recovery and concurrency**. Expected: Concurrent/conflicting jobs, worker restart and interrupted install yield explicit failure/interrupted status; no false success or corrupted job record. Target: Isolated fixture only; confirm locking contract.
- [x] **AT-API-0049 — Backend/configuration failures**. Expected: Missing/invalid schema-4 config or token, unavailable sockets, timeout and malformed backend responses produce documented 503/502 errors. Target: Isolated fixture only.
- [x] **AT-API-0050 — Response safety and complete workflow**. Expected: No tokens/secret contents in discovery/errors/HTML/traces; escaped HTML and bounded responses; disposable dev edit-read-diff-commit-push and deployment pull-install-status round trip verifies final state. Target: Isolated fixture; token; confirm redaction contract.

Implementation order: diagnostics and request validation first; authenticated echo and permissions next; file and Git operations on disposable projects next; deployment, isolation and failure recovery last. A checklist entry is only marked implemented after an executable assertion exists; pass status is recorded separately for each actual host/run. Adding rows here does not add cases to the all recipe until they are implemented and discovered by the runner.

IDs appear in executable test names; never renumber or reuse them. Allocate the next ID for a new behaviour. Keep this table and assertions together in the same commit. Change expectations only for an intentional contract change. Existing test_deploy.py and test_files.py remain separate worker tests.

Runner exits 0 only when all selected cases pass; errors and assertion failures exit 1. Invalid configuration exits 2. Run against the same deployed commit being assessed and record its full commit hash with CI output. These files do not configure CI or deploy anything.

Validation: the six implemented cases passed on dev and live on 13 December 2026, as shown in the user-supplied terminal output. This does not establish coverage for the additional checklist scenarios or identify the deployed commits.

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

`inventory.json` is the expandable host registry. It starts with dev and live over HTTP. Add additional named hosts there. `all` automatically includes new hosts and newly discovered API tests. Live/production hosts require `--include-live`; excluded hosts are listed and never counted as passing. The suite includes authenticated echo as well as discovery, health and rejection cases. It sends credentials only for authenticated cases and does not deploy anything.

`all-tests.json` defines schema-version-2 typed entity groups and execution recipes:

- `groups.hosts`: lists of inventory host IDs, `@other-group` references, or `"all"`.
- `groups.tests`: lists of permanent test IDs, `@other-group` references, or `"all"`.
- `recipes`: named lists of selections. Each selection pairs `hosts` with `tests`, expanding their Cartesian product. A `{ "group": "recipe-name" }` entry includes another recipe.
- Each recipe can contain different selections: all tests on dev and only health tests on live, for example. It does not force the same tests onto every host.
- Duplicate host/test pairs execute once. Unknown references and selected cyclic groups/recipes fail before HTTP requests. Configuration is resolved before live exclusions.

Examples shipped: `dev`, `live`, `all`, `mixed` (six tests on dev, three on live), and `combined` (includes dev and mixed with duplicates removed). `--group` chooses the recipe; `default_group` is all. Without `--include-live`, the default runs dev only. `--dry-run` prints the execution table without requests or reports. `--playbook PATH` chooses another configuration; its inventory path resolves relative to that file. Schema-version-1 playbooks remain supported.

One fresh `run_id` identifies a whole recipe execution. The combined report, each per-host report and each test result carry it. Test rows also carry `host_id` and permanent `test_id`. Each host report has a separate `report_id` for unique filenames, preventing collisions when several hosts share an endpoint. Every execution gets a new ID, even for the same recipe. Combined reports preserve the expanded execution table; historical runs do not depend on later group edits.

Summaries remain under `summaries/`, bounded details under `details/`, combined reports under `playbooks/` in the durable results directory described above. `--results-dir PATH` overrides the destination. History and regression matching remain scoped to environment and endpoint. Combined and per-host summaries are retained indefinitely. Detailed reports retain the latest configured count per environment/endpoint. No backup is configured. Interrupted processes may leave partial host reports without a completed combined report.

Hosts execute sequentially; failures continue to subsequent hosts. Exit 0 means executed tests passed and reports saved; exit 1 indicates test/report failure; exit 2 indicates invalid configuration/execution error. A verified full deployed commit can be supplied per host in inventory; otherwise it stays unknown. Read-only recipes do not change repositories. Enabled fixture cases can write, commit, push, pull and install in explicitly selected disposable projects.

Local verification: 17 execution-layer tests passed using local HTTP fixtures, including mixed selections, nested groups, duplicate removal, cycles, future hosts, shared run IDs, dry-run, failure continuation, history and retention. These are separate from the six API acceptance cases. The all recipe subsequently ran the six API cases successfully against both public dev/live hosts, as confirmed by user-supplied terminal output.

```sh
py -3 -m unittest discover -s acceptance-tests -p test_playbook.py -v
```

## Runtime authentication

Authenticated cases require BRIDGE_TEST_TOKEN in the process environment. The runner fails those cases explicitly when missing; it never reports them as passed or silently skips them. In Git Bash, read it without showing or storing it in shell history:

```sh
read -r -s -p "Bridge test token: " BRIDGE_TEST_TOKEN
export BRIDGE_TEST_TOKEN
```

Direct runner: --token-env NAME selects another environment variable. Inventory hosts can set token_env to the variable name for that host, allowing separate dev/live tokens. Never store token values in inventory or command arguments.

## Filesystem acceptance fixtures

Set BRIDGE_TEST_ALLOW_FIXTURES=1 to enable fixture creation on an authoring host. Each filesystem case creates a new acceptance-fixture-UUID directory under that instance’s configured source root and writes only its own known test files. There is no API delete action; these directories remain for operator cleanup. Fixture setup never replaces an existing directory or file. Without the flag, filesystem cases fail with an explicit prerequisite message. Instances without file-authoring capabilities record these cases as skipped, with a reason; skipped is never counted as passed.

```sh
export BRIDGE_TEST_ALLOW_FIXTURES=1
```

After this change the all recipe includes authenticated and filesystem cases: supply tokens and enable fixtures on the host where the runner executes. Public dev/live runs of the new cases remain pending. Only the original six have confirmed public-host passes.

Test 27 additionally requires BRIDGE_TEST_SCAN_LIMIT_PATH: an isolated pre-seeded directory with over 10000 entries under the configured source root. The test scans it without changing it. The local HTTP fixture supplies this directory in memory; no large public-host fixture has been provisioned. Missing this prerequisite fails explicitly.

Test 35 requires BRIDGE_TEST_LINK_FIXTURE, an isolated pre-seeded directory with target.txt (a separate canary), symlink-file, symlink-dir and hardlink-file. The links must point to separate sacrificial fixture targets, never real application or credential files. The test verifies denial and canary preservation. Local verification uses a simulated HTTP fixture; actual operating-system link enforcement still requires a seeded real-host run.

Git acceptance cases require BRIDGE_TEST_GIT_PROJECT naming a pre-registered disposable acceptance-fixture-* repository plus BRIDGE_TEST_ALLOW_FIXTURES=1. The real Bridge repository is never selected by these fixture tests. Test 37 expects seeded staged.txt (staged modification), unstaged.txt (unstaged modification), and untracked.txt (untracked). Local HTTP fixtures simulate these states; real Git behavior remains pending a seeded-host run.

Test 39 commits all three seeded Git fixture paths and verifies the returned commit plus clean selected-path diff. It changes the disposable fixture repository. Reset/reseed that repository before repeating the full suite. Its local verification exercises a simulated HTTP/job contract, not actual Git commit execution. No new public-host tests or Git commits/pushes have been performed by this implementation session.

Test 40 now has deterministic local worker/Git conflict fixtures; see the implementation note below.

Test 41 submits push only for the registered disposable Git project, polls its terminal job, then independently runs git ls-remote against BRIDGE_TEST_GIT_REMOTE and compares the configured branch tip with the expected commit. The remote must be disposable, credential-free in its URL, and accessible from the runner; Git must be installed. Local verification uses a simulated push API and mocked remote observation, including a regression proving that a mismatched remote tip fails. No real push was executed while implementing this test.

Test 42 requires BRIDGE_TEST_PUSH_FAILURE_PROJECTS containing JSON with two entries, non_fast_forward and authentication_failure. Each entry supplies project (a registered acceptance-fixture-* repository) and remote (a separately readable disposable remote URL/path). Seed the first project behind a diverged remote and the second with push authentication deliberately denied. The case checks failed job causes, unchanged local HEAD and unchanged independently observed remote branch. A separate local fixture check covers live denial of diff/commit/push/standalone-test. All implementation-time push/remote results were simulated; no real pushes ran.


Test 43 uses BRIDGE_TEST_PULL_PROJECTS, a JSON object with exactly clean, dirty, diverged and fetch_failure entries. Each entry supplies project (a registered acceptance-fixture-* project permitting pull) and checkout (the absolute path of that same repository, independently readable by the runner). The clean entry also supplies expected_commit (the full intended remote commit). Run on a host with read access to these disposable checkouts; no SSH observation adapter is provided. Every checkout must contain canary.txt. Seed clean behind its configured remote, dirty with local changes, diverged with incompatible local/remote commits, and fetch_failure with an inaccessible origin. Clean must actually advance; reseed it before repeating the case. The test polls each job, independently observes HEAD/branch/worktree status/diff and canary content hash, and checks failed pulls preserve those observations. Canary observation does not exhaustively compare every untracked file. Local verification uses simulated HTTP jobs and Git observations for both profiles, plus negative checks proving false success and lost canary work are detected; real Git/API integration remains pending. The initial combined-run check exposed simulated fixture state reused between hosts; fixture discovery now reseeds that simulated clean state.

Test 44 uses BRIDGE_TEST_TEST_PROJECTS with exactly passing, failing and unsupported entries. Each provides a registered acceptance-fixture-* project and full commit. Passing/failing entries also provide an absolute state_dir independently readable by the runner, pointing to that project's worker state directory. Use fresh disposable fixtures: receipts for those commits must not already exist. Passing requires a successful test job and a receipt matching the requested commit and job ID; failing requires explicit test-command failure and no receipt; unsupported rejects submission. Live rejects standalone testing without fixture execution. The local HTTP fixtures verify both profiles and deliberately test missing receipts, false receipts after failure, and receipts for the wrong commit. All 24 local runner checks passed; these use simulated jobs and local receipt files, not real project test-command execution. Real-host verification remains pending. Neither installers nor application deployments were invoked.

Test 45 requires BRIDGE_TEST_INSTALL_PROJECTS with receipt, auto_test, installer_failure, stale_commit, no_installer and test_failure entries. Each provides a registered acceptance-fixture-* project and full commit. Receipt and auto_test also provide an absolute state_dir readable by the runner. Configure only sacrificial installers and repositories: this case actually requests installation when run against a real instance. Receipt starts with a valid test receipt for that commit; auto_test starts without one and enables auto_test_install; installer_failure uses an installer that exits nonzero; stale_commit requests a different commit than local HEAD; no_installer omits installer configuration; test_failure enables automatic tests that fail before installer execution. Checks cover invalid/missing/abbreviated hashes, matching job commits and receipts, explicit failures, and absence of installer results when tests or commit validation fail. Local verification uses simulated jobs and receipt files; no installer was executed. Negative local checks detect wrong successful commit, false installer success, and missing automatic-test receipt. Real-host verification remains pending.

Test 46 requires BRIDGE_TEST_JOB_PROJECT naming a clean registered acceptance-fixture-* project with a reachable disposable origin and pull permission, plus the existing fixture opt-in. It submits two sequential pull jobs, checks unique IDs, project/action association, forward-only observed states, successful terminal commit and repeatable terminal lookup. Fast real jobs may finish between polls: observing every intermediate state is not required. Malformed and random unknown IDs must return 422. Local fixtures deliberately expose queued/running/succeeded and include negative checks for wrong project and backwards states. This case can fetch and fast-forward only the selected disposable project; it does not install code. Real-host verification remains pending.

Test 47 requires BRIDGE_TEST_ISOLATION, describing two explicitly selected isolated instances. Top-level fields: project and other_project (two distinct registered acceptance-fixture-* names shared by both instances), environment (the current instance label), markers (project-name to expected isolation-marker.txt UTF-8 content), and peer. Peer contains url (a different exact HTTP(S) endpoint), environment, token_env (defaults to BRIDGE_TEST_PEER_TOKEN), and markers for any readable peer projects. Both project names must permit pull on both instances, with clean sacrificial repositories and reachable disposable origins. Existing fixture opt-in is required. The case submits four pull jobs, rejects cross-project and cross-instance job lookup, rejects a mismatched environment, verifies selected-project markers on readable profiles and file denial on profiles without read permission, and confirms original jobs remain accessible. Independent local HTTP servers with separate job stores exercise this; deliberate shared storage and incorrect file data must fail. This is API-level scope coverage: real root/socket configuration and operating-system separation still require real-instance verification. No installers or application deployments are invoked.

Test 48 first requires successful discovery from the selected endpoint, then loads services/deploy_manager.py from the complete local repository and runs an isolated worker fixture in a temporary directory. It exercises actual per-manager busy guards, inter-manager flock exclusion, atomic JSON job publication and startup recovery. Git validation and installer execution are overridden with deterministic fixture behavior; there is no real install, process kill or server restart. A blocked fixture installer lets a second request hit the busy guard and a second manager hit the shared lock. Releasing it produces an explicit failure; fresh worker startup marks seeded queued/running jobs interrupted while preserving a succeeded record. A negative local check disables recovery and confirms detection. These are local worker-contract checks, not proof of deployed worker behavior. Use Linux with fcntl and the full source checkout; network unavailability still fails discovery. All checklist scenarios now have executable assertions; deployed verification remains pending.

Test 49 requires BRIDGE_TEST_FAILURE_ENDPOINTS with ten entries: missing_config, invalid_config, missing_token, missing_management_token, diagnostic_unavailable, management_unavailable, diagnostic_timeout, management_timeout, malformed_diagnostic and malformed_management. Each supplies url for an isolated, preconfigured broken instance (different from the selected normal endpoint), optionally token_env. Existing fixture opt-in is required. Requests are read-only discovery, diagnostic echo/status or management projects. The case checks JSON failure envelopes, no job submission, 503 for invalid/missing schema-4 config or unavailable backends, 502 for timed-out/malformed backend replies, 503 for missing diagnostic token, and 401 for missing management token as implemented by public/index.php. Timeout requests allow at least 20 seconds to accommodate the 15-second deployment socket timeout. Fixtures must be provisioned separately: this test never alters server configuration, tokens or sockets. Local checks use synthetic HTTP failure replies, including negative checks for false success and wrong status. PHP was unavailable locally, so actual PHP configuration/socket/timeout paths remain unverified. Test 50 is implemented below.

Test 40 now exercises the actual worker snapshot/commit_files implementation using real Git repositories created exclusively under temporary directories. Five deterministic cases cover stale HEAD, stale snapshot, unrelated files already staged, unexpected unrelated staging during add, and selected-file content changing during staging. Every case must raise its specific conflict error, keep HEAD unchanged and preserve unrelated working content; existing unrelated index entries must remain intact outside the deliberately injected staging event. The fixture refuses any attempted commit command after setup. Initial fixture setup commits exist only inside temporary repositories and are never pushed. A negative local check bypasses commit guards and confirms detection. All 41 local runner checks passed after this addition; deployed HTTP/Git behavior remains unverified. Requires Git, Linux and the complete services source checkout. Test 50 is implemented below.

Test 50 requires BRIDGE_TEST_WORKFLOW with project (a registered acceptance-fixture-* project present on both instances), dev and deployment objects (each with exact url and token_env), remote (credential-free disposable remote), branch, deployment_checkout (an absolute runner-readable checkout whose directory name equals project), and secret_canary (at least 12 unique characters seeded into protected .env fixtures on both sides). The dev project must permit read/write/diff/commit/push, the deployment project pull/install, with an approved sacrificial installer and configured test policy. Seed tracked workflow.txt on a clean shared branch; no unrelated staged work may exist. Existing fixture opt-in is required. The case performs versioned edit, exact readback, diff review, scoped commit, push, independent remote-tip observation, deployment pull, exact-commit install and independent deployed-file readback. It scans workflow responses and headers for runtime tokens and the canary, verifies escaped HTML through test 12, tests protected-path denial, and retains the runner's 1 MiB response bound. Configuration/token values are supplied at runtime; do not commit real credentials. Real runs mutate disposable Git repositories and execute the fixture installer; no real push/pull/install ran while implementing this case. Local HTTP/job/Git observation simulations and negative checks detect token leaks, wrong remote commits and wrong deployed bytes. This is coverage for these concrete probes, not a proof of universal redaction or deployed correctness. All 50 scenarios are implemented; actual server commits and prepared fixture integration still need verification.



### Terminal result table

`play.py` prints HOST, TEST ID, DESCRIPTION and RESULT columns as each test finishes.
The inventory host key (for example `dev` or `live`) is the default label; set an optional
`alias` on a host to use another short label. Long labels and descriptions are shortened
for display only; saved report identifiers stay unchanged. OK is green, FAIL and ERROR
red, SKIP yellow. Failure and skip reasons appear below their row. A final total and
combined report path follow the results.

`--dry-run` prints the same columns with NOT RUN and makes no requests or reports.
`--color auto` is the default, with plain output when redirected or NO_COLOR is set.
Use `--color always` to force ANSI colors or `--color never` to disable them.


### Server token loading and redaction

Both runners prefer the explicitly selected token environment variable. For the default
`BRIDGE_TEST_TOKEN`, when absent, authenticated cases can read this checkout's
`var/config/instance.json`. The configured `api_url` must match the test endpoint
(ignoring a trailing slash). The token is read from
`<secrets_root>/blacksheep-bridge/token`, matching the installer; the file must be
absolute, readable and not a symlink. No token is copied into inventory or Git.

Loaded tokens and BRIDGE_*TOKEN* environment values are replaced with `[REDACTED]`
in runner console output, formatted test tracebacks and saved JSON reports, including
raw, URL-escaped and JSON-escaped token strings. Authentication headers still use
the original value. This does not sanitize independent server logs, unrelated tools,
or arbitrary transformations of secrets. Never enable shell tracing around credentials.

On the dev Linux server, `python3 acceptance-tests/play.py --group dev-auth-worker`
retries AT-API-0019 through 0025 and the Linux-dependent component cases 0040 and
0048. It excludes the 18 already-passing cases and fixture-dependent cases.
Other filesystem, Git, job and workflow cases still require disposable fixtures;
automatic token loading does not create those fixtures or claim those cases pass.

Local verification fixtures support Python 3.8: prefix removal uses a compatible helper rather than Python 3.9-only str.removeprefix.

AT-API-0040 initializes disposable repositories using `git init` followed by `git symbolic-ref HEAD refs/heads/main`, supporting Git versions without `git init -b`.


### Consistent verification output

Use `python3 acceptance-tests/play.py --verify` for the local verification suite.
It displays HOST, TEST ID, DESCRIPTION and RESULT using the same colored, aligned
table as `--group dev-auth-worker`. Verification rows use `local` as the host and
VFY sequence numbers (display labels, not permanent acceptance IDs). Full unittest
source IDs and diagnostics are saved under the results directory's `verification`
folder. Colors follow `--color auto|always|never` in either mode.
