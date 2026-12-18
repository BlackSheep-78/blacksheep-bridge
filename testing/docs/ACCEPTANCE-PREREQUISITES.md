# DEV acceptance prerequisites and failure classification

The current runner is `testing/play.py`, using `testing/playbooks/acceptance.json` and `testing/tests.json`. Use `--host dev` and never `--include-live` for this audit. A successful dry run proves selection only, not that the real suite will pass.

## Confirmed from DEV full run (18 December 2026)

- **Runner defect (substep 5.1):** `MCP-AUTH-0006` failed to import sibling `mcp_auth_0007`. Fixed in `testing/play.py` by temporarily including each case's directory during module import. Must rerun to confirm the full suite advances past this case.
- **Missing isolated fixture configuration:** `AT-API-0047` expects `BRIDGE_TEST_ISOLATION` with distinct disposable `acceptance-fixture-*` projects, a peer endpoint, and `BRIDGE_TEST_ALLOW_FIXTURES=1`. No such configuration was present.
- **Missing isolated failure endpoints:** `AT-API-0049` expects `BRIDGE_TEST_FAILURE_ENDPOINTS` with ten distinct isolated scenarios: `missing_config`, `invalid_config`, `missing_token`, `missing_management_token`, `diagnostic_unavailable`, `management_unavailable`, `diagnostic_timeout`, `management_timeout`, `malformed_diagnostic`, `malformed_management`. These must be real controlled endpoints, never the LIVE service.
- **Missing disposable workflow fixture:** `AT-API-0050` requires `BRIDGE_TEST_ALLOW_FIXTURES=1`, `BRIDGE_TEST_WORKFLOW` with a disposable `acceptance-fixture-*` project, separate dev/deployment endpoints and runtime token environment variables, and a unique secret canary.
- **Probable test-source defect:** `AT-API-0048` resolves `services/deploy_manager.py` relative to `testing/tests/acceptance/`, which points to `testing/tests/services` rather than the repository's `services/`. Correct and validate that path independently; it is not proof of a Bridge runtime failure.

Do not populate fixture flags with fabricated data or weaken assertions to turn these failures green. Fixture provisioning is a separate controlled operation and must use isolated DEV resources with disposable projects. Never point failure-injection tests at LIVE.

## Classification workflow

1. Fix runner/test-source defects and verify with focused tests.
2. Provision and validate each isolated fixture before enabling the corresponding destructive/failure-injection acceptance case.
3. Run the full DEV suite, capture every case result, and classify remaining failures as **product regression**, **test defect**, **missing prerequisite**, or **environment constraint**. Do not count missing-prerequisite cases as passed.
4. Sign off only when all required acceptance cases actually pass, or document any explicitly accepted exclusions with evidence and scope.

Current DEV full run ended with exit code 1; it is not a release approval.
