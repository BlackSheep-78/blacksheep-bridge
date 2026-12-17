# Blacksheep Bridge

Independent dev and live APIs with per-instance configuration and workers.

- Dev: browse and edit source files, review Git diffs, commit, push, pull, test and run configured installers.
- Live: pull and run configured installers; file editing, commits and pushes are disabled.
- File updates require the SHA-256 version returned by read; commits require the reviewed HEAD and snapshot.

See [docs/MIGRATION.md](docs/MIGRATION.md) for authentication, limits and activation instructions.


Existing repositories can be cloned and registered with `clone_repository` on either instance; see DEPLOYMENT.md.

## Planned: dynamic MCP tool registry

Design recorded 16 December 2026; implementation and deployment remain pending.

Use one registry in code to define each tool's name, description, JSON input schema, handler, implementation status and required permissions. Generate MCP discovery and execution routing from those same definitions, validating arguments and checking authorization on every call. Advertise only implemented tools enabled for the instance and authorized for the caller; hiding a tool never replaces execution-time permission checks.

Adding a definition and handler, then deploying, should update the server's tool catalogue without a separate manual connector-definition edit. Permission changes should affect availability at runtime. ChatGPT may cache discovery and require a refresh before changes appear; server automation still removes one manual maintenance step. Automatic client refresh is not guaranteed.

Start with read-only projects discovery in DEV. The inspected bridge_core.php gates it with BRIDGE_OAUTH_ALLOW_PROJECTS=1 (or the broader BRIDGE_OAUTH_ALLOW_ACTIONS=1); verify the deployed version and enable only the narrow project capability initially. Preserve instance permissions and the separation between DEV and LIVE.

Validate discovery, successful project listing, invalid arguments, denied calls and catalogue changes after deployment. Existing discovery currently advertises actions even when execution is disabled; the registry should eliminate this mismatch.
