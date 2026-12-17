# Projects manifest migration

This change migrates only `projects`. `tools.manifest.json` supplies its MCP definition, REST discovery metadata, enabled state, supported transports and fixed handler selection. Standard MCP fields are retained; Bridge-only settings live under `x-bridge` and are removed from MCP discovery responses. `tools.manifest.schema.json` describes the version 1 document. Runtime validation rejects unsupported settings and fails closed.

Both adapters authenticate before calling the shared manifest execution path. The instance must still grant `projects`. MCP passes the validated OAuth identity and no longer requires `BRIDGE_OAUTH_ALLOW_PROJECTS` or `BRIDGE_OAUTH_ALLOW_ACTIONS` for this tool. Other tools retain their existing gate. The installer checks the manifest before activating services; no separate activation flag is needed for `projects`.

Authorization remains the existing single-owner model: Google authorization admits only `BRIDGE_OAUTH_ALLOWED_EMAIL`, and the OAuth guard validates bearer tokens and client identity. REST still uses its protected deployment token, which is an owner-level machine credential rather than a per-user identity. This commit does not introduce a multi-user permission database or broaden who can sign in. Future multi-user support must resolve permissions from each authenticated subject before granting access; enabling a tool globally is never a user grant.

The manifest can disable `projects` globally or limit it to MCP or REST. Unknown handlers, invalid arguments, environment mismatches, missing identities and missing instance permissions are rejected. Handlers are selected from a fixed code allowlist; JSON cannot name arbitrary executable files or commands.

## Validation

Run `php testing/tests/unit/projects_manifest.php` for 21 authorization, discovery, validation and routing checks. The success-path checks verify that authorized requests reach the worker connection stage; they intentionally use a temporary root with no real deployment socket. Run `python3 testing/tests/unit/projects_rest_discovery.py` for three REST discovery checks (`PHP_BIN` can select an alternate PHP executable). PHP syntax, shell syntax, JSON Schema validation and all 24 behavioral checks were verified locally; PHP ran through WebAssembly. This does not substitute for a real Apache/OAuth/worker acceptance test.

After the normal commit, push, pull and installation on DEV, call `projects` through ChatGPT and POST `{"action":"projects"}` through REST using the protected deployment header. Both must return the registered repositories. Confirm an unauthenticated request is rejected. Refresh ChatGPT tool definitions if necessary; this stateless adapter still advertises `listChanged: false`.

Suggested commit: `Enable projects through shared tools manifest`.

Keep other naming migrations (`hosts.manifest.json`, `tests.manifest.json`) for later commits.
