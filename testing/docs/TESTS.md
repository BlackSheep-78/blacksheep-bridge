# Bridge test catalog

Run against an explicitly selected, bootstrapped Bridge instance:

```sh
python3 acceptance-tests/run.py --environment development --url https://YOUR-HOST/
python3 acceptance-tests/run.py --environment development --url https://YOUR-HOST/ --case AT-API-0001
```

Alternatively set BRIDGE_BASE_URL. Python 3 standard library only; no packages required. Authenticated cases require a runtime token. No default live URL. Discovery/validation cases are read-only; authenticated command cases run fixed diagnostics. Filesystem cases create isolated fixture files only when explicitly enabled. Git fixture cases can commit changes inside the explicitly selected disposable repository; push cases publish only the explicitly selected disposable fixture repository. Explicitly enabled fixture cases 43, 45–47 and 50 may pull or install code only in selected disposable projects; do not point them at application repositories. Redirects fail rather than silently testing a different endpoint. A working schema-4 instance configuration and token file are preconditions; 503 means the instance needs attention, not a skipped test.

## Acceptance coverage checklist

**Authoritative test inventory — updated 13 December 2026.** docs/TESTS.md owns the permanent AT-API and VFY ID mappings. Implementation, local verification and deployed execution are separate statuses. A checked implementation box means executable assertions exist, not that the deployed behavior passed.

**50 AT-API cases implemented.** Dev evidence confirms endpoint cases 0001–0025 passed across earlier runs. Hybrid cases 0040 and 0048 passed in the server retry, but their substantive conflict/recovery assertions run local worker code after endpoint discovery; deployed conflict and recovery behavior remains unverified. Of the remaining 23 cases, 22 are blocked by missing disposable fixtures or isolated endpoints, and 0036 is inapplicable on dev and pending on live. No complete deployed acceptance-suite pass is claimed.

**55 VFY checks implemented.** The previous server run confirmed all 52 checks then present passed. The subsequent table-formatting version had 53 checks passing locally. The new registry consistency check increases the inventory to 54; the preceding 54-check version passed locally; the additional selection/continuation check is validated separately below. VFY checks are local component/integration checks, including simulated services. They are not 54 additional deployed API tests.

The first six cases have historical dev/live pass evidence from 13 December, with deployed commit unrecorded. Later dev evidence includes the 18-case baseline at a584388 and the nine-case retry after the Git-compatibility update; the retry screenshot confirms its totals but does not show its full commit hash. Live beyond those historical six remains pending.

This is the maintained coverage inventory based on the current API source and documentation, not a recovered copy of the earlier twenty-test discussion. Each scenario may need several boundary or negative examples. IDs remain permanent. Contract qualifications in individual entries remain coverage limitations until resolved. Authenticated cases take tokens at runtime; mutating and failure-injection cases use disposable projects or isolated instances.

- [x] **AT-API-0001 — GET endpoint discovery**. Expected: 200, JSON, ok=true, API identity and request list. Target: dev and live. **Progress:** Implemented. Dev: passed endpoint checks; live: historical pass (commit unrecorded).
- [x] **AT-API-0002 — GET ?test=php**. Expected: 200, JSON, PHP service identity. Target: dev and live. **Progress:** Implemented. Dev: passed endpoint checks; live: historical pass (commit unrecorded).
- [x] **AT-API-0003 — Unknown diagnostic name**. Expected: 400, JSON error. Target: dev and live. **Progress:** Implemented. Dev: passed endpoint checks; live: historical pass (commit unrecorded).
- [x] **AT-API-0004 — Invalid view**. Expected: 400, JSON error. Target: dev and live. **Progress:** Implemented. Dev: passed endpoint checks; live: historical pass (commit unrecorded).
- [x] **AT-API-0005 — POST echo without token**. Expected: 401, JSON error. Target: dev and live. **Progress:** Implemented. Dev: passed endpoint checks; live: historical pass (commit unrecorded).
- [x] **AT-API-0006 — PUT endpoint**. Expected: 405, JSON error. Target: dev and live. **Progress:** Implemented. Dev: passed endpoint checks; live: historical pass (commit unrecorded).
- [x] **AT-API-0007 — Socket diagnostic**. Expected: 200; confirms socket connection without claiming a Python response. Target: Both. **Progress:** Implemented. Dev: passed endpoint checks; live: pending.
- [x] **AT-API-0008 — Full-chain diagnostic**. Expected: 200; Python identity, matching message and verified request trace. Target: Both. **Progress:** Implemented. Dev: passed endpoint checks; live: pending.
- [x] **AT-API-0009 — Ping diagnostic**. Expected: 200; valid Python response and matching message. Target: Both. **Progress:** Implemented. Dev: passed endpoint checks; live: pending.
- [x] **AT-API-0010 — Status diagnostic**. Expected: 200; valid Python service response. Target: Both. **Progress:** Implemented. Dev: passed endpoint checks; live: pending.
- [x] **AT-API-0011 — GET echo diagnostic**. Expected: 200; echoes supplied message exactly. Target: Both. **Progress:** Implemented. Dev: passed endpoint checks; live: pending.
- [x] **AT-API-0012 — HTML discovery view**. Expected: 200 text/html; readable discovery with escaped dynamic values. Target: Both. **Progress:** Implemented. Dev: passed endpoint checks; live: pending.
- [x] **AT-API-0013 — JSON view and trace contract**. Expected: 200 JSON; correct host environment, endpoint, advertised capabilities and ordered observed trace. Target: Both. **Progress:** Implemented. Dev: passed endpoint checks; live: pending.
- [x] **AT-API-0014 — Message boundaries and Unicode**. Expected: Empty and 1000-byte strings accepted; multibyte text preserved; over 1000 bytes rejected with 400. Target: Both. **Progress:** Implemented. Dev: passed endpoint checks; live: pending.
- [x] **AT-API-0015 — Malformed diagnostic parameters**. Expected: Array/non-string test, view or message rejected with 400; no PHP crash. Target: Both. **Progress:** Implemented. Dev: passed endpoint checks; live: pending.
- [x] **AT-API-0016 — Unsupported HTTP methods**. Expected: DELETE/PATCH/OPTIONS rejected with 405 and Allow header; HEAD rejected with 405 and no response body. Target: Both; HEAD rejects with 405 and no response body. **Progress:** Implemented. Dev: passed endpoint checks; live: pending.
- [x] **AT-API-0017 — Invalid diagnostic token**. Expected: POST with wrong X-Bridge-Token rejected with 401; no operation executed. Target: Both. **Progress:** Implemented. Dev: passed endpoint checks; live: pending.
- [x] **AT-API-0018 — Invalid management token**. Expected: Wrong X-Bridge-Deploy-Token rejected before worker execution; 401 when HTTP management enabled, 403 when transport policy blocks HTTP. Target: Both. **Progress:** Implemented. Dev: passed endpoint checks; live: pending.
- [x] **AT-API-0019 — Authenticated echo**. Expected: Valid diagnostic token yields exact echoed message and Python identity. Target: Both; token. **Progress:** Implemented. Dev: passed endpoint checks; live: pending.
- [x] **AT-API-0020 — Malformed POST JSON and fields**. Expected: Malformed JSON, missing/wrong-type message and unknown operation rejected with 400 after authentication. Target: Both; token. **Progress:** Implemented. Dev: passed endpoint checks; live: pending.
- [x] **AT-API-0021 — Request size limits**. Expected: Authenticated diagnostic body above 8192 bytes and management body above 786432 bytes rejected with 413; boundary requests handled correctly. Target: Both; token. **Progress:** Implemented. Dev: passed endpoint checks; live: pending.
- [x] **AT-API-0022 — Allowed fixed diagnostic commands**. Expected: Each advertised allowlisted command executes and returns its documented output/status; unavailable commands are denied with 403. Target: Both; token. **Progress:** Implemented. Dev: passed endpoint checks; live: pending.
- [x] **AT-API-0023 — Command injection and live command denial**. Expected: Unlisted/injected commands rejected on dev; diagnostic commands denied with 403 on live; no injected side effect. Target: Both; token; isolated probe. **Progress:** Implemented. Dev: passed endpoint checks; live: pending.
- [x] **AT-API-0024 — Project discovery**. Expected: Authenticated projects request returns this instance's registered projects, branches and supported actions; secrets excluded. Target: Both; token. **Progress:** Implemented. Dev: passed endpoint checks; live: pending.
- [x] **AT-API-0025 — Management validation and permissions**. Expected: Unknown action/project, malformed fields and unavailable capabilities rejected; no job or mutation for invalid requests. Target: Both; token. **Progress:** Implemented. Dev: passed endpoint checks; live: pending.
- [x] **AT-API-0026 — Folder listing and pagination**. Expected: Dev list returns expected entries; offset/limit pages have no gaps/duplicates; invalid bounds rejected. Target: Dev; token; fixture. **Progress:** Implemented. Deployed run: blocked — disposable fixtures or isolated endpoints not prepared.
- [x] **AT-API-0027 — Recursive scan of existing repository folders**. Expected: Read existing blacksheep-bridge folders through deployed list/scan requests; validate paths, pagination, uniqueness and that directly listed entries appear in the recursive scan. No files are created; no fixture flag is required. No folders: explicit skip. **Progress:** Updated implementation; deployed rerun pending. Dedicated size/depth-limit coverage is not claimed by this basic case.
- [x] **AT-API-0028 — File read and version**. Expected: Dev read returns exact base64 bytes and matching SHA-256 for text, binary and empty files. Target: Dev; token; fixture. **Progress:** Implemented. Deployed run: blocked — disposable fixtures or isolated endpoints not prepared.
- [x] **AT-API-0029 — Source search and pagination**. Expected: Dev search matches expected files/content; page boundaries and result limits handled without silent omission. Target: Dev; token; fixture. **Progress:** Implemented. Deployed run: blocked — disposable fixtures or isolated endpoints not prepared.
- [x] **AT-API-0030 — Directory creation**. Expected: Dev mkdir creates requested directory; existing-path and invalid-parent behavior follows documented contract. Target: Dev; token; disposable fixture. **Progress:** Implemented. Deployed run: blocked — disposable fixtures or isolated endpoints not prepared.
- [x] **AT-API-0031 — New file creation**. Expected: Dev write with create=true creates exact UTF-8/base64 content; existing file is not overwritten by create. Target: Dev; token; disposable fixture. **Progress:** Implemented. Deployed run: blocked — disposable fixtures or isolated endpoints not prepared.
- [x] **AT-API-0032 — Versioned file update**. Expected: Matching expected_sha256 updates file atomically and returns verifiable new bytes/version. Target: Dev; token; disposable fixture. **Progress:** Implemented. Deployed run: blocked — disposable fixtures or isolated endpoints not prepared.
- [x] **AT-API-0033 — Stale or missing write version**. Expected: Stale/missing expected_sha256 rejects existing-file write and preserves original bytes. Target: Dev; token; disposable fixture. **Progress:** Implemented. Deployed run: blocked — disposable fixtures or isolated endpoints not prepared.
- [x] **AT-API-0034 — File payload and encoding limits**. Expected: 512 KiB file boundary, oversized content, malformed base64 and unsupported encoding handled explicitly without partial writes. Target: Dev; token; disposable fixture. **Progress:** Implemented. Deployed run: blocked — disposable fixtures or isolated endpoints not prepared.
- [x] **AT-API-0035 — Path and credential protection**. Expected: Absolute/parent traversal, symlink/hardlink access, .git, var, secrets, .ssh and .env paths rejected across read/write/list/scan/search/mkdir. Target: Dev; token; isolated fixture. **Progress:** Implemented. Deployed run: blocked — disposable fixtures or isolated endpoints not prepared.
- [x] **AT-API-0036 — Live filesystem denial**. Expected: All file read/list/scan/search/write/mkdir actions unavailable on deployment profile; no filesystem changes. Target: Live; token; isolated probe. **Progress:** Implemented. Dev: not applicable (skipped); live: pending.
- [x] **AT-API-0037 — Git status**. Expected: Read-only status of the registered Bridge repository validates HEAD, branch, status format and no truncation. On the matching server, compare HEAD, branch and changed-file status with Git directly and verify the snapshot is unchanged. An explicitly configured disposable repo additionally checks staged, unstaged and untracked paths. **Progress:** Passed on dev through the acceptance API (2026-12-13), including comparison with local Git; all 55 verification checks also passed.
- [x] **AT-API-0038 — Git diff and review snapshot**. Expected: Explicit individual paths yield expected patch, expected_head and expected_snapshot; broad/invalid paths rejected. Target: Dev; token; disposable repo. **Progress:** Implemented. DEV targeted run: PASS (disposable fixtures, report testing/reports/run-20261218T174855592272Z.json). 
- [x] **AT-API-0039 — Scoped Git commit**. Expected: Exact reviewed paths, HEAD, snapshot and author produce async commit containing only intended changes. Target: Dev; token; disposable repo. **Progress:** Implemented. DEV targeted run: PASS (disposable fixtures, report testing/reports/run-20261218T174855592272Z.json). 
- [x] **AT-API-0040 — Git commit conflict protections**. Expected: Stale HEAD/snapshot, unexpected staging and changes during staging prevent commit; unrelated work preserved. Target: Dev; token; disposable repo. **Progress:** Implemented. Server run: passed hybrid local-worker + discovery case; deployed conflict/recovery acceptance: pending.
- [x] **AT-API-0041 — Git push**. Expected: Expected HEAD pushes to configured origin/branch; poll job to success and verify remote commit. Target: Dev; token; disposable remote. **Progress:** Implemented. DEV targeted run: PASS (disposable fixtures, report testing/reports/run-20261218T174855592272Z.json). 
- [x] **AT-API-0042 — Git push failures and live authoring denial**. Expected: Stale HEAD/non-fast-forward/auth failure reported without force; live diff/commit/push/standalone-test denied. Target: Both; token; disposable repo/remote. **Progress:** Implemented. DEV targeted run: PASS (disposable fixtures, report testing/reports/run-20261218T174855592272Z.json). LIVE denial not exercised in this DEV run.
- [x] **AT-API-0043 — Git pull**. Expected: Clean selected project pulls intended branch/commit asynchronously; dirty/diverged/failing pull preserves work and reports failure. Target: Both profiles; disposable fixture only. **Progress:** Implemented. DEV targeted run: PASS (disposable fixtures, report testing/reports/run-20261218T174855592272Z.json). 
- [x] **AT-API-0044 — Standalone project test**. Expected: Dev tests exact requested commit; failure prevents a valid receipt; unsupported project/live action rejected. Target: Dev/live; token; disposable fixture. **Progress:** Implemented. DEV targeted run: PASS (report testing/reports/run-20261218T182154350424Z.json); LIVE denial not exercised.
- [x] **AT-API-0045 — Install and commit pinning**. Expected: Install requires full exact local commit and approved installer; Bridge test receipt respected or tests run internally; failure never reported as success. Target: Both profiles; disposable fixture only. **Progress:** Implemented. Manifest receipt enforcement corrected and 109 internal tests passed on installed DEV revision 2387f91. Isolated installer acceptance remains pending.
- [x] **AT-API-0046 — Async job lifecycle and lookup**. Expected: Submission yields job ID; poll queued/running/terminal state with correct project; unknown/malformed job IDs rejected. Target: Both; token; disposable fixture. **Progress:** Implemented. DEV targeted run: PASS (disposable fixtures, report testing/reports/run-20261218T174855592272Z.json). 
- [x] **AT-API-0047 — Per-instance and project isolation**. Expected: Dev/live jobs, roots, sockets and project data remain isolated; job/project identifiers cannot cross scopes. Target: Both; token; isolated fixture. **Progress:** Implemented. Deployed run: blocked — disposable fixtures or isolated endpoints not prepared.
- [x] **AT-API-0048 — Failure recovery and concurrency**. Expected: Concurrent/conflicting jobs, worker restart and interrupted install yield explicit failure/interrupted status; no false success or corrupted job record. Target: Isolated fixture only; confirm locking contract. **Progress:** Implemented. Server run: passed hybrid local-worker + discovery case; deployed conflict/recovery acceptance: pending.
- [x] **AT-API-0049 — Backend/configuration failures**. Expected: Missing/invalid schema-4 config or token, unavailable sockets, timeout and malformed backend responses produce documented 503/502 errors. Target: Isolated fixture only. **Progress:** Implemented. Deployed run: blocked — disposable fixtures or isolated endpoints not prepared.
- [x] **AT-API-0050 — Response safety and complete workflow**. Expected: No tokens/secret contents in discovery/errors/HTML/traces; escaped HTML and bounded responses; disposable dev edit-read-diff-commit-push and deployment pull-install-status round trip verifies final state. Target: Isolated fixture; token; confirm redaction contract. **Progress:** Implemented. Deployed run: blocked — disposable fixtures or isolated endpoints not prepared.

Implementation order: diagnostics and request validation first; authenticated echo and permissions next; file and Git operations on disposable projects next; deployment, isolation and failure recovery last. A checklist entry is only marked implemented after an executable assertion exists; pass status is recorded separately for each actual host/run. Adding rows here does not add cases to the all recipe until they are implemented and discovered by the runner.

IDs appear in executable test names; never renumber or reuse them. Allocate the next ID for a new behaviour. Keep this table and assertions together in the same commit. Change expectations only for an intentional contract change. Existing test_deploy.py and test_files.py remain separate worker tests.

Runner exits 0 only when all selected cases pass; errors and assertion failures exit 1. Invalid configuration exits 2. Run against the same deployed commit being assessed and record its full commit hash with CI output. These files do not configure CI or deploy anything.

Validation evidence and limitations are recorded in the authoritative inventory above; implementation checkboxes are not pass indicators.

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

The all recipe includes authenticated and filesystem cases. Supply tokens and prepare disposable fixtures before selecting these cases. Current per-case deployment progress is recorded in the authoritative inventory above.

Test 27 additionally requires BRIDGE_TEST_SCAN_LIMIT_PATH: an isolated pre-seeded directory with over 10000 entries under the configured source root. The test scans it without changing it. The local HTTP fixture supplies this directory in memory; no large public-host fixture has been provisioned. Missing this prerequisite fails explicitly.

Test 35 requires BRIDGE_TEST_LINK_FIXTURE, an isolated pre-seeded directory with target.txt (a separate canary), symlink-file, symlink-dir and hardlink-file. The links must point to separate sacrificial fixture targets, never real application or credential files. The test verifies denial and canary preservation. Local verification uses a simulated HTTP fixture; actual operating-system link enforcement still requires a seeded real-host run.

Git acceptance cases require BRIDGE_TEST_GIT_PROJECT naming a pre-registered disposable acceptance-fixture-* repository plus BRIDGE_TEST_ALLOW_FIXTURES=1. The real Bridge repository is never selected by these fixture tests. Test 37 expects seeded staged.txt (staged modification), unstaged.txt (unstaged modification), and untracked.txt (untracked). Local HTTP fixtures simulate these states; real Git behavior remains pending a seeded-host run.

Test 39 commits all three seeded Git fixture paths and verifies the returned commit plus clean selected-path diff. It changes the disposable fixture repository. Reset/reseed that repository before repeating the full suite. Its local verification exercises a simulated HTTP/job contract, not actual Git commit execution. No new public-host tests or Git commits/pushes have been performed by this implementation session.

Test 40 now has deterministic local worker/Git conflict fixtures; see the implementation note below.

Test 41 submits push only for the registered disposable Git project, polls its terminal job, then independently runs git ls-remote against BRIDGE_TEST_GIT_REMOTE and compares the configured branch tip with the expected commit. The remote must be disposable, credential-free in its URL, and accessible from the runner; Git must be installed. Local verification uses a simulated push API and mocked remote observation, including a regression proving that a mismatched remote tip fails. No real push was executed while implementing this test.

Test 42 requires BRIDGE_TEST_PUSH_FAILURE_PROJECTS containing JSON with two entries, non_fast_forward and authentication_failure. Each entry supplies project (a registered acceptance-fixture-* repository) and remote (a separately readable disposable remote URL/path). Seed the first project behind a diverged remote and the second with push authentication deliberately denied. The case checks failed job causes, unchanged local HEAD and unchanged independently observed remote branch. A separate local fixture check covers live denial of diff/commit/push/standalone-test. All implementation-time push/remote results were simulated; no real pushes ran.


Test 43 uses BRIDGE_TEST_PULL_PROJECTS, a JSON object with exactly clean, dirty, diverged and fetch_failure entries. Each entry supplies project (a registered acceptance-fixture-* project permitting pull) and checkout (the absolute path of that same repository, independently readable by the runner). The clean entry also supplies expected_commit (the full intended remote commit). Run on a host with read access to these disposable checkouts; no SSH observation adapter is provided. Every checkout must contain canary.txt. Seed clean behind its configured remote, dirty with local changes, diverged with incompatible local/remote commits, and fetch_failure with an inaccessible origin. Clean must actually advance; reseed it before repeating the case. The test polls each job, independently observes HEAD/branch/worktree status/diff and canary content hash, and checks failed pulls preserve those observations. Canary observation does not exhaustively compare every untracked file. Local verification uses simulated HTTP jobs and Git observations for both profiles, plus negative checks proving false success and lost canary work are detected; real Git/API integration remains pending. The initial combined-run check exposed simulated fixture state reused between hosts; fixture discovery now reseeds that simulated clean state.

Test 44 uses BRIDGE_TEST_TEST_PROJECTS with exactly passing, failing and unsupported entries. Each provides a registered acceptance-fixture-* project and full commit. Passing/failing entries also provide an absolute state_dir independently readable by the runner, pointing to that project's worker state directory. Use fresh disposable fixtures: receipts for those commits must not already exist. Passing requires a successful test job and a receipt matching the requested commit and job ID; failing requires explicit test-command failure and no receipt; unsupported rejects submission. Live rejects standalone testing without fixture execution. The local HTTP fixtures verify both profiles and deliberately test missing receipts, false receipts after failure, and receipts for the wrong commit. Current VFY inventory and verification evidence are recorded in the registry below. DEV targeted verification passed on 18 December 2026 (report testing/reports/run-20261218T182154350424Z.json); LIVE standalone denial remains unverified. Neither installers nor application deployments were invoked in this targeted run.

Test 45 requires BRIDGE_TEST_INSTALL_PROJECTS with receipt, auto_test, installer_failure, stale_commit, no_installer and test_failure entries. Each provides a registered acceptance-fixture-* project and full commit. Receipt and auto_test also provide an absolute state_dir readable by the runner. Configure only sacrificial installers and repositories: this case actually requests installation when run against a real instance. Receipt starts with a valid test receipt for that commit; auto_test starts without one and enables auto_test_install; installer_failure uses an installer that exits nonzero; stale_commit requests a different commit than local HEAD; no_installer omits installer configuration; test_failure enables automatic tests that fail before installer execution. Checks cover invalid/missing/abbreviated hashes, matching job commits and receipts, explicit failures, and absence of installer results when tests or commit validation fail. Local verification uses simulated jobs and receipt files; no installer was executed. Negative local checks detect wrong successful commit, false installer success, and missing automatic-test receipt. Real-host verification remains pending.

Test 46 requires BRIDGE_TEST_JOB_PROJECT naming a clean registered acceptance-fixture-* project with a reachable disposable origin and pull permission, plus the existing fixture opt-in. It submits two sequential pull jobs, checks unique IDs, project/action association, forward-only observed states, successful terminal commit and repeatable terminal lookup. Fast real jobs may finish between polls: observing every intermediate state is not required. Malformed and random unknown IDs must return 422. Local fixtures deliberately expose queued/running/succeeded and include negative checks for wrong project and backwards states. This case can fetch and fast-forward only the selected disposable project; it does not install code. Real-host verification remains pending.

Test 47 requires BRIDGE_TEST_ISOLATION, describing two explicitly selected isolated instances. Top-level fields: project and other_project (two distinct registered acceptance-fixture-* names shared by both instances), environment (the current instance label), markers (project-name to expected isolation-marker.txt UTF-8 content), and peer. Peer contains url (a different exact HTTP(S) endpoint), environment, token_env (defaults to BRIDGE_TEST_PEER_TOKEN), and markers for any readable peer projects. Both project names must permit pull on both instances, with clean sacrificial repositories and reachable disposable origins. Existing fixture opt-in is required. The case submits four pull jobs, rejects cross-project and cross-instance job lookup, rejects a mismatched environment, verifies selected-project markers on readable profiles and file denial on profiles without read permission, and confirms original jobs remain accessible. Independent local HTTP servers with separate job stores exercise this; deliberate shared storage and incorrect file data must fail. This is API-level scope coverage: real root/socket configuration and operating-system separation still require real-instance verification. No installers or application deployments are invoked.

Test 48 first requires successful discovery from the selected endpoint, then loads services/deploy_manager.py from the complete local repository and runs an isolated worker fixture in a temporary directory. It exercises actual per-manager busy guards, inter-manager flock exclusion, atomic JSON job publication and startup recovery. Git validation and installer execution are overridden with deterministic fixture behavior; there is no real install, process kill or server restart. A blocked fixture installer lets a second request hit the busy guard and a second manager hit the shared lock. Releasing it produces an explicit failure; fresh worker startup marks seeded queued/running jobs interrupted while preserving a succeeded record. A negative local check disables recovery and confirms detection. These are local worker-contract checks, not proof of deployed worker behavior. Use Linux with fcntl and the full source checkout; network unavailability still fails discovery. All checklist scenarios have executable assertions; see the per-case progress above for current execution evidence.

Test 49 requires BRIDGE_TEST_FAILURE_ENDPOINTS with ten entries: missing_config, invalid_config, missing_token, missing_management_token, diagnostic_unavailable, management_unavailable, diagnostic_timeout, management_timeout, malformed_diagnostic and malformed_management. Each supplies url for an isolated, preconfigured broken instance (different from the selected normal endpoint), optionally token_env. Existing fixture opt-in is required. Requests are read-only discovery, diagnostic echo/status or management projects. The case checks JSON failure envelopes, no job submission, 503 for invalid/missing schema-4 config or unavailable backends, 502 for timed-out/malformed backend replies, 503 for missing diagnostic token, and 401 for missing management token as implemented by public/index.php. Timeout requests allow at least 20 seconds to accommodate the 15-second deployment socket timeout. Fixtures must be provisioned separately: this test never alters server configuration, tokens or sockets. Local checks use synthetic HTTP failure replies, including negative checks for false success and wrong status. PHP was unavailable locally, so actual PHP configuration/socket/timeout paths remain unverified. Test 50 is implemented below.

Test 40 now exercises the actual worker snapshot/commit_files implementation using real Git repositories created exclusively under temporary directories. Five deterministic cases cover stale HEAD, stale snapshot, unrelated files already staged, unexpected unrelated staging during add, and selected-file content changing during staging. Every case must raise its specific conflict error, keep HEAD unchanged and preserve unrelated working content; existing unrelated index entries must remain intact outside the deliberately injected staging event. The fixture refuses any attempted commit command after setup. Initial fixture setup commits exist only inside temporary repositories and are never pushed. A negative local check bypasses commit guards and confirms detection. Current VFY inventory and verification evidence are recorded in the registry below. Requires Git, Linux and the complete services source checkout. Test 50 is implemented below.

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
runs all local verification checks followed by all 50 AT-API cases. Verification failure does not prevent the AT-API stage from being attempted. Missing prerequisites still produce explicit failures.
Other filesystem, Git, job and workflow cases still require disposable fixtures;
automatic token loading does not create those fixtures or claim those cases pass.

Local verification fixtures support Python 3.8: prefix removal uses a compatible helper rather than Python 3.9-only str.removeprefix.

AT-API-0040 initializes disposable repositories using `git init` followed by `git symbolic-ref HEAD refs/heads/main`, supporting Git versions without `git init -b`.


### Consistent verification output

Use `python3 acceptance-tests/play.py --verify` for the local verification suite.
It displays HOST, TEST ID, DESCRIPTION and RESULT using the same colored, aligned
table as `--group dev`. Verification rows use `local` as the host and
stable VFY IDs loaded from the registry in TESTS.md (separate from AT-API IDs). Full unittest
source IDs and diagnostics are saved under the results directory's `verification`
folder. Colors follow `--color auto|always|never` in either mode.

## Authoritative VFY registry

IDs are permanent: never renumber or reuse them. Add a new ID at the end when adding a check, even if execution order changes. The runner reads this table to label normal verification runs, and the registry check verifies a one-to-one mapping to executable checks. The source name identifies the exact method; the description states what it checks. Every row executes locally; any HTTP services used are simulated local fixtures. Synthetic suites injected by unit tests are not catalog entries.

| ID | Executable check | What it checks | Execution/progress |
| --- | --- | --- | --- |
| VFY-0001 | `test_playbook.ConsoleOutputTests.test_alignment_color_alias_and_failure` | alignment color alias and failure | Local pass; server pass in prior 52-check version |
| VFY-0002 | `test_playbook.ConsoleOutputTests.test_plain_output_and_long_values` | plain output and long values | Local pass; server pass in prior 52-check version |
| VFY-0003 | `test_playbook.CredentialSafetyTests.test_auto_load_and_endpoint_binding` | auto load and endpoint binding | Local pass; server pass in prior 52-check version |
| VFY-0004 | `test_playbook.CredentialSafetyTests.test_console_wrapper_and_nested_metadata` | console wrapper and nested metadata | Local pass; server pass in prior 52-check version |
| VFY-0005 | `test_playbook.CredentialSafetyTests.test_explicit_environment_wins` | explicit environment wins | Local pass; server pass in prior 52-check version |
| VFY-0006 | `test_playbook.CredentialSafetyTests.test_failed_assertion_console_and_reports_are_redacted` | failed assertion console and reports are redacted | Local pass; server pass in prior 52-check version |
| VFY-0007 | `test_playbook.PlaybookTests.test_all_cases_default_dev` | all cases default dev | Local pass; server pass in prior 52-check version |
| VFY-0008 | `test_playbook.PlaybookTests.test_all_future_hosts_and_dry_run` | all future hosts and dry run | Local pass; server pass in prior 52-check version |
| VFY-0009 | `test_playbook.PlaybookTests.test_backend_failures` | backend failures | Local pass; server pass in prior 52-check version |
| VFY-0010 | `test_playbook.PlaybookTests.test_backend_false_success_detected` | backend false success detected | Local pass; server pass in prior 52-check version |
| VFY-0011 | `test_playbook.PlaybookTests.test_backend_wrong_error_status_detected` | backend wrong error status detected | Local pass; server pass in prior 52-check version |
| VFY-0012 | `test_playbook.PlaybookTests.test_bad_options_rejected` | bad options rejected | Local pass; server pass in prior 52-check version |
| VFY-0013 | `test_playbook.PlaybookTests.test_complete_workflow` | complete workflow | Local pass; server pass in prior 52-check version |
| VFY-0014 | `test_playbook.PlaybookTests.test_cycles_and_unknown_group_rejected` | cycles and unknown group rejected | Local pass; server pass in prior 52-check version |
| VFY-0015 | `test_playbook.PlaybookTests.test_include_live_and_separate_history` | include live and separate history | Local pass; server pass in prior 52-check version |
| VFY-0016 | `test_playbook.PlaybookTests.test_install_both_profiles` | install both profiles | Local pass; server pass in prior 52-check version |
| VFY-0017 | `test_playbook.PlaybookTests.test_install_failure_false_success_detected` | install failure false success detected | Local pass; server pass in prior 52-check version |
| VFY-0018 | `test_playbook.PlaybookTests.test_install_missing_auto_receipt_detected` | install missing auto receipt detected | Local pass; server pass in prior 52-check version |
| VFY-0019 | `test_playbook.PlaybookTests.test_install_wrong_commit_detected` | install wrong commit detected | Local pass; server pass in prior 52-check version |
| VFY-0020 | `test_playbook.PlaybookTests.test_isolation_distinct_instances` | isolation distinct instances | Local pass; server pass in prior 52-check version |
| VFY-0021 | `test_playbook.PlaybookTests.test_isolation_shared_job_store_detected` | isolation shared job store detected | Local pass; server pass in prior 52-check version |
| VFY-0022 | `test_playbook.PlaybookTests.test_isolation_wrong_file_marker_detected` | isolation wrong file marker detected | Local pass; server pass in prior 52-check version |
| VFY-0023 | `test_playbook.PlaybookTests.test_job_lifecycle_both_profiles` | job lifecycle both profiles | Local pass; server pass in prior 52-check version |
| VFY-0024 | `test_playbook.PlaybookTests.test_job_state_regression_detected` | job state regression detected | Local pass; server pass in prior 52-check version |
| VFY-0025 | `test_playbook.PlaybookTests.test_job_wrong_project_detected` | job wrong project detected | Local pass; server pass in prior 52-check version |
| VFY-0026 | `test_playbook.PlaybookTests.test_live_files_denied` | live files denied | Local pass; server pass in prior 52-check version |
| VFY-0027 | `test_playbook.PlaybookTests.test_live_git_actions_denied` | live git actions denied | Local pass; server pass in prior 52-check version |
| VFY-0028 | `test_playbook.PlaybookTests.test_nested_groups_mixed_pairs_and_run_id` | nested groups mixed pairs and run id | Local pass; server pass in prior 52-check version |
| VFY-0029 | `test_playbook.PlaybookTests.test_placeholder_rejected` | placeholder rejected | Local pass; server pass in prior 52-check version |
| VFY-0030 | `test_playbook.PlaybookTests.test_pull_both_profiles` | pull both profiles | Local pass; server pass in prior 52-check version |
| VFY-0031 | `test_playbook.PlaybookTests.test_pull_false_success_is_detected` | pull false success is detected | Local pass; server pass in prior 52-check version |
| VFY-0032 | `test_playbook.PlaybookTests.test_pull_lost_work_is_detected` | pull lost work is detected | Local pass; server pass in prior 52-check version |
| VFY-0033 | `test_playbook.PlaybookTests.test_push_remote_mismatch_fails` | push remote mismatch fails | Local pass; server pass in prior 52-check version |
| VFY-0034 | `test_playbook.PlaybookTests.test_recipe_overlap_deduplicated` | recipe overlap deduplicated | Local pass; server pass in prior 52-check version |
| VFY-0035 | `test_playbook.PlaybookTests.test_retention_and_regression` | retention and regression | Local pass; server pass in prior 52-check version |
| VFY-0036 | `test_playbook.PlaybookTests.test_select_test_and_host` | select test and host | Local pass; server pass in prior 52-check version |
| VFY-0037 | `test_playbook.PlaybookTests.test_standalone_both_profiles` | standalone both profiles | Local pass; server pass in prior 52-check version |
| VFY-0038 | `test_playbook.PlaybookTests.test_standalone_failed_receipt_detected` | standalone failed receipt detected | Local pass; server pass in prior 52-check version |
| VFY-0039 | `test_playbook.PlaybookTests.test_standalone_missing_receipt_detected` | standalone missing receipt detected | Local pass; server pass in prior 52-check version |
| VFY-0040 | `test_playbook.PlaybookTests.test_standalone_wrong_commit_detected` | standalone wrong commit detected | Local pass; server pass in prior 52-check version |
| VFY-0041 | `test_playbook.PlaybookTests.test_subtest_failures_record_one_case` | subtest failures record one case | Local pass; server pass in prior 52-check version |
| VFY-0042 | `test_playbook.PlaybookTests.test_unknown_host_rejected` | unknown host rejected | Local pass; server pass in prior 52-check version |
| VFY-0043 | `test_playbook.PlaybookTests.test_unknown_id_rejected` | unknown id rejected | Local pass; server pass in prior 52-check version |
| VFY-0044 | `test_playbook.PlaybookTests.test_unreachable_host_continues` | unreachable host continues | Local pass; server pass in prior 52-check version |
| VFY-0045 | `test_playbook.PlaybookTests.test_worker_bypassed_commit_guards_detected` | worker bypassed commit guards detected | Local pass; server pass in prior 52-check version |
| VFY-0046 | `test_playbook.PlaybookTests.test_worker_commit_conflicts` | worker commit conflicts | Local pass; server pass in prior 52-check version |
| VFY-0047 | `test_playbook.PlaybookTests.test_worker_missing_recovery_detected` | worker missing recovery detected | Local pass; server pass in prior 52-check version |
| VFY-0048 | `test_playbook.PlaybookTests.test_worker_recovery_fixture` | worker recovery fixture | Local pass; server pass in prior 52-check version |
| VFY-0049 | `test_playbook.PlaybookTests.test_workflow_leaked_token_detected` | workflow leaked token detected | Local pass; server pass in prior 52-check version |
| VFY-0050 | `test_playbook.PlaybookTests.test_workflow_remote_mismatch_detected` | workflow remote mismatch detected | Local pass; server pass in prior 52-check version |
| VFY-0051 | `test_playbook.PlaybookTests.test_workflow_wrong_deployed_file_detected` | workflow wrong deployed file detected | Local pass; server pass in prior 52-check version |
| VFY-0052 | `test_playbook.Python38CompatibilityTests.test_prefix_removal_preserves_nonmatching_strings` | prefix removal preserves nonmatching strings | Local pass; server pass in prior 52-check version |
| VFY-0053 | `test_playbook.VerificationTableTests.test_table_counts_failures_subtests_skips_and_report` | table counts failures subtests skips and report | Local pass; new table check, server result not yet reviewed |
| VFY-0054 | `test_playbook.RegistryTests.test_catalog_registry_matches_executable_checks` | Catalog registry matches executable checks | Local pass; new registry check, server run pending |

| VFY-0055 | `test_playbook.PlaybookTests.test_configured_verification_failure_still_runs_all_api_cases` | Configured verification failure still runs every API case | Focused local validation passed; server run pending |

## Remaining acceptance work

- Prepare disposable filesystem fixtures for AT-API-0026–0035, including file creation 0031, and verify through the deployed Bridge.
- Prepare disposable Git repositories/remotes and job/test/install fixtures for 0037–0039 and 0041–0046.
- Prepare paired isolated instances and failure/workflow fixtures for 0047, 0049 and 0050.
- Run 0036 on live with its applicable deployment permissions.
- Add or adapt deployed-endpoint conflict and recovery coverage for 0040/0048; their current local worker checks do not prove deployed behavior.
- Record target, actual deployed commit, pass/fail/blocked status and report for each real run. Keep unknown commit values explicit.

No existing AT-API scenario is absent from the source merely because it was not selected. Remaining work includes fixture preparation, deployed execution, and the endpoint-coverage gaps above; the full deployed system is not yet accepted.


## Complete selection from all-tests.json

The playbook selects local verification with `verification: {"tests": "all"}` and explicitly lists all 50 AT-API IDs in its all test group. The limited dev-auth-worker recipe is removed. `--group dev` runs both complete lists against dev. The default all recipe selects both target hosts; live remains explicitly gated by `--include-live`. `--verify` alone remains a local-only command.

## Automatic file-test setup (current update)

On a matching local authoring instance, play.py automatically enables and prepares the filesystem test data for cases 0026–0035. Test 0027 scans the existing registered blacksheep-bridge repository and creates no test data itself. The other file cases create uniquely named folders through Bridge; cleanup removes only their own UUID-named folders afterward. The link-protection data is automatically created and removed in the configured project root. No manual flags are needed for this local-server file setup.

All ten file cases 0026–0035 passed locally through an HTTP test adapter using the real services/file_access.py implementation and real disk files. That adapter is not the deployed PHP Bridge, so deployed verification remains pending. Registry consistency and Python 3.8 syntax checks passed. The full VFY suite was not repeated for this update.

Automatic setup for later Git/job/installer/isolation/failure/workflow cases is unfinished. The last deployed full run remains 27 passed, 22 failed, 1 skipped until a new server report replaces it.
