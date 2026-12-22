# File and Git authoring — 13 December 2026

The same application source runs separately in each installation, using a local schema-4 var/config/instance.json. A required bootstrap profile configures capabilities; runtime code does not infer permissions from an environment name.

## Dev / authoring profile

The configured project root is /srv/dev. Authenticated API actions can list/scan folders, read/search source files, create directories, and create/update files. Paths are relative to that root, or to a registered repository when project is supplied. Reads return base64 bytes and a SHA-256 version. Existing-file writes require expected_sha256; new files require create=true. Writes are atomic and refuse version conflicts. Symlink traversal, hardlinked file access, parent traversal, absolute paths and .git, var, secrets, .ssh and .env paths are blocked.

Git actions are project-scoped: git_status, diff, pull, commit, push, test and install. Diff requires an explicit list of individual paths. The historical implementation required expected_head, expected_snapshot, and explicit author fields for commits. These are not architectural requirements: the newer `BRIDGE_V1_RESPONSIBILITY_BOUNDARY.md` (19 December 2026) governs Git behavior. Bridge authorizes Git capability access and forwards permitted operations; Git and the server environment own author identity, repository configuration, and ordinary Git execution rules. Mechanical safety and concurrency checks remain required in the internal execution layer. Push requires expected_head and uses the configured origin/branch without force. Commit and push are asynchronous jobs; poll status. Pull still refuses a dirty checkout.

## Live / deployment profile

Live management allows pull, install, project discovery and job status only. Read-only echo/health diagnostics remain available, but fixed diagnostic commands are disabled on live. Filesystem reads/edits, diff, commit, push and standalone test are rejected. Bridge install runs its own configured tests internally if the exact local commit lacks a test receipt. Neither instance connects to the other's checkout, workers or job records.

Bootstrap registers Git repositories only under its own root. Bridge uses install-bridge.sh and its configured Python/PHP/shell test pipeline. For other projects, a regular root install.sh is registered if present. Projects without an approved installer advertise no install action; an operator can configure a different relative installer in root-owned instance.json. Other projects have no test or HTTP health command configured by default, so installation success for them means installer exit 0, not an independently verified application health result. Push authentication to GitHub must already work for the server worker; this update does not provision write-capable SSH keys.

## Limits and authentication

All new actions use X-Bridge-Deploy-Token at the existing per-instance URL. Per-file read/write limit: 512 KiB. Management request limit: 768 KiB. Folder listing supports offset and limit (up to 500 entries); scan is bounded to 10,000 entries and 20 levels. Search processes pages of 100 entries with up to 200 matches. If a match page is too large, narrow path/query. Binary read/write uses base64. Missing configuration fails closed. Source file access deliberately excludes runtime and credential storage. Root-run workers remain trusted code executors, not an OS sandbox.

## Activation

After Drive sync, commit/push the changed source on the laptop, including services/file_access.py and test_files.py. Then, on the server:

```sh
(
set -e
cd /srv/dev/blacksheep-bridge
git pull --ff-only
sudo env PYTHONDONTWRITEBYTECODE=1 python3 -m unittest -q test_deploy.py test_files.py
sudo bash install-deploy.sh --environment dev --profile authoring --url http://dev.bridge.blacksheep-node-c04fe.com/
cd /srv/apps/blacksheep-bridge
git pull --ff-only
sudo env PYTHONDONTWRITEBYTECODE=1 python3 -m unittest -q test_deploy.py test_files.py
sudo bash install-deploy.sh --environment live --profile deployment --url http://live.bridge.blacksheep-node-c04fe.com/
)
```

Worker changes require this manual per-instance bootstrap. Shared secrets and separate dev/live services and sockets are preserved. Bootstrap updates config to schema 4. Source pulls and configuration generation are not atomic; a short unavailable response can occur during activation. Do not run installer/bootstrap through the old worker for this transition.

## Verification

55 tests passed locally; one real worker process test was skipped because this workspace denies Unix sockets. Tests include source reading/writing and conflicts, path/symlink/hardlink protections, folder pagination/search, a real edit/diff/commit/push round trip against temporary local Git repositories, stale Git reviews, staging races, non-fast-forward push, live permission denials, and local install/test behavior. PHP parser syntax, shell and embedded Python syntax passed. New code has not been activated on the user's server or tested against its public APIs. Earlier 128 API passes apply to the prior version.
