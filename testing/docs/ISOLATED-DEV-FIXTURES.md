# Isolated DEV fixture provisioning

Status: deployment prerequisites identified; provisioning itself requires explicit local operator activation. Do not promote to LIVE based on this document.

## Acceptance scope

Latest full DEV report on revision `7fbef747299a2db906d81a6d2c0897d21d6eac69`: 46 PASS, 11 FAIL (missing prerequisites), 3 SKIP. AT-API-0026, 0033, 0034, 0035 and 0040 now pass.

The subsequent DEV-only targeted run of `acceptance-git-fixtures` on 2026-12-18 verified AT-API-0038, 0039, 0041, 0042, 0043 and 0046: 6 PASS, 0 FAIL, 0 SKIP; report `testing/reports/run-20261218T174855592272Z.json`. A later targeted DEV run also passed AT-API-0044 (report `testing/reports/run-20261218T182154350424Z.json`). Across these three recorded runs, 53 of 60 distinct acceptance cases have passed; four remain unresolved (0045, 0047, 0049, 0050), and three remain recorded as skips in the full DEV report (0036, MCP-AUTH-0009, MCP-AUTH-0010). This is not a single complete passing acceptance run or a LIVE sign-off. The targeted playbook is committed as `5fa1b5515c4aab47de6902d63b657070faac133d` in DEV.

| Cases | Disposable fixture requirement |
| --- | --- |
| 0038, 0039, 0041 | Registered independent checkout with staged, unstaged, and untracked canaries; local bare remote; scoped commit and push. |
| 0042 | Non-fast-forward push and real authentication-denied push; independently readable remote for each. |
| 0043, 0046 | Four independent pull checkouts: clean-behind, dirty, diverged, fetch failure; state/canary observation; clean successful fixture reused for lifecycle. |
| 0044 | Three projects: manifest tests passing, failing, and unsupported. Observe actual receipt creation under the DEV job-state directory. |
| 0045 | Six scenarios: existing real receipt, automatic test, installer failure, stale commit, absent installer, failing tests. |
| 0047 | Two disposable projects registered on both DEV and isolated peer. Compare project and job boundary enforcement. |
| 0049 | Ten distinct isolated endpoints exercising actual PHP config/token/socket failures and timeout/malformed backend replies. |
| 0050 | Disposable authoring and deployment endpoints, independent state and tokens, shared local remote, harmless installer and protected secret canary. |

## Guardrails

- No real repository, GitHub project, LIVE service, production token, or real application checkout is used as a fixture.
- DEV checkouts must be separate, independent and directly beneath `/srv/dev`, named `acceptance-fixture-*`. Local bare remotes, socket endpoints and peer services must be separate from existing projects. Never use public DNS or listen publicly for fixture endpoints.
- The protected runtime configuration is `/srv/dev/blacksheep-bridge/var/config/instance.json` (schema 4). Preserve existing project entries. Only an explicit operator-controlled setup may register new fixtures. The existing remote API intentionally cannot write protected config, .git, or service environment.
- Runtime fixture metadata must be supplied through a protected DEV-only environment file. Do not transmit tokens, secret canaries, or protected file contents through chat or reports.
- Review dry-run output first. Refuse existing paths, symlinks, duplicate fixture names, or non-DEV instance configuration; never automatically remove existing repos.
- Verify each seeded state with independent Git observations before running acceptance. Missing prerequisites remain failures.
- Register, activate and observe each stage separately. No restart of LIVE is permitted.

## Installer policy resolved in source; AT-API-0045 still pending

Installed DEV revision `2387f91c3251acc1e6a8429b422f43f7497c51e7` fixes manifest test-receipt enforcement. All 109 internal tests passed, including explicit missing/invalid receipt refusal, receipt preservation, automatic test success and failure, and genuinely testless applications. The running DEV worker was verified at that commit, with all ten disposable fixtures and five existing projects still registered. The normal DEV authoring configuration remains explicit-test-first. Automatic installation tests must run only on a separate fixture instance configured for that policy, not by altering the normal DEV or LIVE policy. A real, previously successful test job must create the pre-existing receipt; never fabricate one. AT-API-0045 end-to-end acceptance has not yet been claimed.

## Endpoint fixtures

Thirteen distinct non-LIVE, loopback-only URLs are required: one peer, ten failure scenarios, and two workflow roles. Use real Bridge PHP/worker code and separate fixture roots with fixture-only credentials; missing/invalid config and missing tokens must be genuine, socket fault listeners must produce actual backend unavailability, timeouts, or malformed replies. Validate metadata with `testing/fixture_preflight.py`, followed by real connectivity and behavior checks.

The first implementation stage is local disposable Git fixtures. The endpoint stage is separate and must not be enabled until all roots and credentials are validated.

## First-stage operator commands

The new `testing/provision_git_fixtures.py` stages seven fresh disposable Git checkouts for AT-API-0038/0039/0041/0042/0043/0046. It was locally syntax-checked and self-tested with actual Git repositories and a loopback-only read service that denies push authentication. No real server data was changed in the local test.

From the DEV Bridge checkout:

```sh
cd /srv/dev/blacksheep-bridge
python3 testing/provision_git_fixtures.py
python3 testing/provision_git_fixtures.py --self-test
sudo python3 testing/provision_git_fixtures.py --apply
```

The apply command creates exclusively new paths, prints the protected registry fragment and EnvironmentFile locations, and prints the command for the fixture-only Git read service. It does **not** merge the active registry, load the runtime environment, start that service, or restart the DEV worker. The operator should review the output paths and then perform a separate, controlled activation. Keep generated fixture details and state private. Re-seed fresh disposable Git states for a subsequent complete run, rather than reusing mutated ones.

## Activation of generated Git fixtures

After successful provisioning, use the generated 12-character run ID. Pause other DEV clients and ensure no jobs are active. First verify the activation tool's local validation logic, then perform a read-only VPS preflight as root:

```sh
python3 testing/activate_git_fixtures.py --self-test
sudo python3 testing/activate_git_fixtures.py --run RUN_ID
```

Only after preflight passes and the operator explicitly approves the short DEV-only maintenance window, repeat the second command with `--apply`. The activator validates the exact protected configuration, original worker identity, seven disposable checkout entries, and environment mapping. It creates a protected configuration backup, merges without replacing original projects, starts the fixed loopback read-only authentication fixture, loads the run-specific worker environment, and restarts the identified DEV deploy worker. It verifies the complete DEV registry and loaded fixture environment and attempts transaction rollback if activation fails. The self-test covers pure validation and merge logic, not the VPS systemd transaction; operator preflight and post-activation verification are required. No LIVE operation is included.

## Standalone test fixtures (AT-API-0044)

The standalone provisioner stages three new clean disposable Git checkouts with a passing unittest manifest, a failing unittest manifest, and an unsupported no-manifest configuration. It never writes a test receipt. Its local self-test uses real repositories and tests.

```sh
python3 testing/provision_test_fixtures.py --self-test
sudo python3 testing/provision_test_fixtures.py --apply
```

As a separate operator-controlled step, pause all DEV clients and validate the run ID generated by provisioning. The activator adds only the three standalone projects and a separate protected worker environment file without replacing the seven existing Git fixtures. Its offline self-test checks metadata, preservation, collision refusal and simulated rollback. Actual systemd changes require a successful VPS dry-run and explicit `--apply`.

```sh
python3 testing/activate_test_fixtures.py --self-test
sudo python3 testing/activate_test_fixtures.py --run RUN_ID
# Only after reviewing successful dry-run and approving DEV-only maintenance:
sudo python3 testing/activate_test_fixtures.py --run RUN_ID --apply
```

Once activation is verified, use the protected fixture environment to run only AT-API-0044. No LIVE test or install is included. Re-seed fresh fixtures for future runs; a successful passing receipt must not predate the test.

```sh
sudo systemd-run --wait --pipe --collect \
  --property=EnvironmentFile=/srv/dev/acceptance-fixture-test-storage-RUN_ID/fixture.env \
  --property=WorkingDirectory=/srv/dev/blacksheep-bridge \
  /usr/bin/python3 -u testing/play.py --playbook acceptance --test AT-API-0044 --host dev
```

## AT-API-0045 private temporary installer harness

`testing/at45_fixture_harness.py` creates a fresh temporary copy of the reviewed Bridge source, six independent Git repositories and local remotes, and independent state. Its automatic test policy is enabled only in the temporary worker, never in the real DEV instance. It seeds the prior valid receipt using an actual successful test job and exercises the manifest-backed test contract. Run as a non-root user; no systemd, Apache, active registry, production token or LIVE configuration is accessed or changed.

```sh
cd /srv/dev/blacksheep-bridge
sudo -u www-data -- python3 testing/at45_fixture_harness.py --bridge-source /srv/dev/blacksheep-bridge --self-test
sudo -u www-data -- python3 testing/at45_fixture_harness.py --bridge-source /srv/dev/blacksheep-bridge --acceptance
```

The first command exercises actual worker behavior; all six cases passed locally through Registry/Manager (the local execution environment lacked Unix socket access and PHP). That is not REST acceptance. The second runs the unchanged AT-API-0045 against an actual temporary loopback PHP endpoint and independent Bridge worker, using a synthetic token and exact test runner. It requires PHP CLI and Unix socket access. The temporary authoring-profile worker has automatic testing enabled specifically to exercise that policy; this run does not establish a deployed LIVE or normal DEV authoring policy check. The normal DEV explicit-receipt policy has separate internal verification. Only record AT-API-0045 as passed if the real acceptance runner reports PASS, not merely the worker self-test. All temporary services and fixtures are cleaned up afterward.

## AT-API-0049 private backend fault harness

`testing/at49_fault_harness.py` creates eleven distinct disposable loopback PHP endpoints using copied Bridge source, private configuration, and synthetic credentials. Ten endpoints exercise the exact acceptance contract: missing or invalid configuration, absent diagnostic or management token, unavailable diagnostic or management socket, timeout on each socket, and malformed reply from each socket. The discovery endpoint does not imply full backend health. No active registry, systemd service, Apache configuration, real token, DEV or LIVE service is modified.

```sh
cd /srv/dev/blacksheep-bridge
sudo -u www-data -- python3 testing/at49_fault_harness.py --self-test
sudo -u www-data -- python3 testing/at49_fault_harness.py --bridge-source /srv/dev/blacksheep-bridge --acceptance
```

All ten local plan and handler checks passed, but these did not open sockets or run PHP. Exact acceptance requires PHP CLI and Unix sockets on the VPS and a PASS from the unchanged AT-API-0049 acceptance runner. The temporary endpoints and fault listeners are cleaned up afterward.
