# Blacksheep Bridge — DEV handover

**Checkpoint:** 18 December 2026 (Europe/Paris). Pause work for today. Resume from the verification fixes below. Keep all work on DEV; do not deploy, restart, or change LIVE.

## Current repository and release status

- Project: `blacksheep-bridge`, DEV checkout, branch `main`.
- Tested code revision: `282f188e99ba1848786084ce5ddcac78e87fd9d7` (committed and pushed; workspace was clean). This handover is a documentation-only change after that revision.
- The isolated 47/50 harness was committed at that revision; its tested SHA-256 was `e3bf296cd16f300d885cfab387e6c1b9c6b7a7f1aa2256e23ba886f6075622d4`.
- Remote internal regression on that revision: **109 tests passed** (11.398 s); PHP syntax checks for `public/index.php` and `templates/response.php` passed. Remote job `526d375ed69340a3a6d6f6e9265ca34e` succeeded; push job `89b60963b2f24b1db33650ae214496b3` succeeded.
- No release tag or LIVE deployment has been performed.

## Test inventory and evidence

`testing/tests.json` contains **115 registered tests**: 50 API acceptance, 10 MCP/OAuth acceptance, and 55 verification. The additional harness self-tests and fault scenarios are not separate registry entries.

| Group | Status | Notes |
| --- | --- | --- |
| DEV API acceptance | 49/49 applicable passed (46 independently evidenced + 3 operator-reported) | AT-API-0036 is LIVE-only and correctly skipped on DEV. |
| MCP/OAuth acceptance | 10/10 passed | Both previously skipped interactive tests completed in DEV. |
| Formal verification | 50/55 passed; 5 failed; 0 skipped | SHA-256-verified copy of DEV, run against local isolated fixtures only. Two stale test assumptions identified. |
| Internal regression | 109/109 passed | Tested code revision above; no PHP syntax failures. |

Acceptance evidence:

- Earlier general DEV report: `testing/reports/run-20261218T171937486109Z.json`. Later focused Git report `testing/reports/run-20261218T174855592272Z.json` confirms 38, 39, 41, 42, 43 and 46 passed.
- AT-API-0044 passed in `testing/reports/run-20261218T182154350424Z.json`; AT-API-0045 passed the exact loopback REST acceptance and all six installation scenarios (operator console returned by email).
- AT-API-0047, 0049, 0050: operator read the combined guarded script's final line aloud: `SUCCESS: exact acceptance tests 47, 49 and 50 completed.` The script prints that only after all three exact harness acceptance invocations exit successfully. Raw console output has not yet been received for archiving. The isolated temporary reports are removed by their harnesses.
- MCP-AUTH-0009 PASS: `testing/reports/run-20261218T185934695197Z.json`; MCP-AUTH-0010 PASS: `testing/reports/run-20261218T190138799991Z.json`. All ten OAuth acceptance cases now passed.
- Overall acceptance: 59/60 passed including the three operator-reported results; the remaining AT-API-0036 requires LIVE and is out of current scope.

## Formal verification regression: unresolved

Original verified DEV-source local run: `run-20261218T192335957240Z.json`, 50 PASS / 5 FAIL / 0 SKIP. This was the exact 55-case verification playbook run against an isolated SHA-256-verified source mirror with local test fixtures, not a LIVE operation.

| Failed IDs | Root cause |
| --- | --- |
| VFY-0009, VFY-0030, VFY-0031, VFY-0032 | `testing/run_legacy.py`, legacy AT-API-0040 fixture: staging mutation hooks trigger only for `git add --` while the reviewed worker force-stages with `git add -f --`. The expected test race is not injected. The standalone AT-API-0040 wrapper already recognizes both forms. These failures do not demonstrate a worker guard bypass; the legacy test fixture needs updating without weakening its safeguards. |
| VFY-0055 | `testing/tests/verification/vfy_0055.py` still asserts 105 total / 50 acceptance rather than 115 / 60 after the 10 MCP tests were added. Preserve uniqueness, path existence, and playbook selection assertions. |

## Candidate repair, not applied to DEV

A minimal patch was made in the isolated local mirror only; the follow-up verification run was initiated, but no final rerun result has been confirmed at the time of this handover. Do not mark the five failures fixed until the exact report confirms it. The temporary mirror is not durable, so the exact candidate changes are preserved here.

Original SHA-256s:

- `testing/run_legacy.py`: `89bf399bba1a7f6390c12dfefd2da7c974cdc01c4b7f5132d56c5306e1c2622a`.
- `testing/tests/verification/vfy_0055.py`: `e6c55079555c77f7bd16f02427b6495231d0cf52d73e57a55a16a53ed58f3985`.

Candidate changes:

- In the legacy AT-API-0040 `FixtureManager.git` method, change `if args[:2] == ('add', '--'):` to `if args[:2] == ('add', '--') or args[:3] == ('add', '-f', '--'):`. Keep both staging-race and unexpected-staging hooks and all assertions.
- In VFY-0055 change total count to 115 and acceptance count to 60; keep verification count 55 and uniqueness checks. Add explicit checks for the exact expected API (AT-API-0001..0050), MCP (MCP-AUTH-0001..0010), and verification (VFY-0001..0055) ID sets, preserving existing file and playbook checks:

```python
acceptance_ids = {t['id'] for t in catalog if t['category'] == 'acceptance'}
self.assertEqual(acceptance_ids, {f'AT-API-{n:04d}' for n in range(1, 51)} |
                {f'MCP-AUTH-{n:04d}' for n in range(1, 11)})
self.assertEqual({t['id'] for t in catalog if t['category'] == 'verification'},
                 {f'VFY-{n:04d}' for n in range(1, 56)})
```

Candidate SHA-256s (local only): `be06d209dc67b03148b5c433bc04a9f773884e7773353e1c1b2d542ec624b6b2` for run_legacy.py; `010ca8b606ddf750cac90d5a91fcb754d1e6d39211272f00d1156034921a27ac` for vfy_0055.py.

## Tomorrow — resume here

1. Review the two candidate test-only changes above, verify the original hashes, and ensure the exact verification rerun covers all 115 registered files. No changes were made to DEV for these fixes today.
2. Apply only the reviewed corrections on DEV; commit the two files and push once verified. Run the exact verification playbook: `python3 -u testing/play.py --playbook verification --host dev` (from the DEV checkout). Expect **55/55 PASS**, no skips/failures. Retain the report.
3. Rerun the internal Bridge test API against the resulting clean committed DEV revision; preserve test receipt and report. Review the acceptance evidence, especially the operator-reported three-test run; archive console output when available. Run relevant affected acceptance cases if needed.
4. Confirm DEV readiness and produce a release candidate only after all DEV verification gates pass. Do not change LIVE or execute AT-API-0036 without George's explicit instruction.

### Operational limitation

Current DEV Bridge API accepts approved internal tests or the entire reviewed acceptance playbook, but rejects individual acceptance selections (`Unsupported acceptance argument`) and does not expose the standalone isolated harnesses. The combined operator script was used for 47/49/50. Future improvement: expose explicitly allowlisted isolated verification/harness cases as bounded asynchronous DEV-only test jobs (no arbitrary shell execution).
