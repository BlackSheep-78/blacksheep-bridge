# Deployment status — 12 December 2026

The instructions below are historical and must not be used as the current deployment procedure.

## Current source layout

The API is public/bridge.php, presentation is templates/response.php, Python services are in services/, and systemd definitions are in deploy/. Current installers require /srv/apps/blacksheep-bridge. The current source uses the shared credential at /srv/apps/secrets/blacksheep-bridge/token, outside Git. This is a description of source configuration, not verification of the live server.

## Deployment readiness

The newer docs/MIGRATION.md specifies separate /srv/dev and /srv/apps checkouts but explicitly says implementation is pending. Current scripts still target /srv/apps. Its older migration commands are historical too. A deployment procedure implementing the agreed separation must be completed and tested before treating that design as ready.

Before deployment: verify the laptop/GitHub/server versions and actual paths; reconcile legacy files without removing anything still used; confirm runtime files are untracked; implement and validate the intended environment selection, commit promotion, health checks and rollback. Changes to the deployment worker require manual SSH handling.

The runtime exclusion /var/ has been added to the Drive .gitignore. This does not untrack files already in Git and does not change laptop or server copies. See FILE_MAP.md for the inventory and remaining issues.

---

## Historical deployment guide (preserved for reference)

# Blacksheep Bridge — pull / install / status

Updated 2026-12-12: filenames now describe their purpose. No server deployment has been performed.

## Apply the updated files locally

In your existing Git checkout, rename the two tracked files first:

```sh
git mv echo_service.py diagnostic_service.py
git mv install.sh install-bridge.sh
```

Then extract this package into that same checkout, replacing matching files. The package includes the latest Drive source and matching configuration, installer, tests and documentation.

```sh
python3 -m unittest -v test_deploy.py
bash -n install-bridge.sh install-deploy.sh
git diff --check
git add -A
git diff --cached --stat
git commit -m "Use descriptive bridge filenames and include deployment support"
git push
```

Review staged changes before committing. The current Drive files include deployment additions beyond the existing GitHub checkout. The installer accepts its previous configuration marker for upgrades; the old live Python file may remain unused after deployment.

## One-time server bootstrap

SSH to your server and change into the EXISTING blacksheep-bridge Git checkout, the same directory used for your earlier pull/install commands. Its exact absolute path has not been verified here; do not substitute the live /opt/blacksheep-bridge directory, which is not the Git source checkout.

```sh
git status --short
git pull --ff-only
sudo bash install-deploy.sh
```

Bootstrap records this checkout, its current branch and its approved GitHub origin. It checks noninteractive GitHub access. If the root Git fetch cannot authenticate, stop and configure a read-only GitHub deploy key for the server; do not paste a personal token into source code.

The diagnostic bridge account remains unprivileged. A separate root-run worker accepts only pull/install/status for this configured repository. That worker can execute the repository's installer as root, so anyone able to push to the configured branch can deploy server code. Use only your trusted repository.

## HTTPS and credentials

Existing diagnostics continue to work as before. Deployment requests require HTTPS and a separate random deployment token. The token is generated on the server in /etc/blacksheep-bridge/deploy-token, never embedded in the code or email. Keep it private.

If HTTPS is not already configured for blacksheep-node-c04fe.com, configure it before using remote deployment. On an Ubuntu Apache installation using Certbot, the usual interactive setup is:

```sh
sudo apt-get update
sudo apt-get install certbot python3-certbot-apache
sudo certbot --apache --no-redirect -d blacksheep-node-c04fe.com
```

This requires working DNS and reachable ports 80/443. Keep HTTP available for the existing installer's loopback diagnostic checks (--no-redirect). Certificate issuance and live Apache configuration have NOT been tested or changed by this package.

## Three API requests

POST https://blacksheep-node-c04fe.com/openai/bridge with Content-Type: application/json and X-Bridge-Deploy-Token: <server deployment token>.

1. Pull: {"action":"pull"}. Returns a job_id immediately. Poll status until the job state is succeeded or failed. Success returns the full commit hash.
2. Install: {"action":"install","commit":"<full 40-character hash returned by pull>"}. Returns another job_id. The worker survives diagnostic-service restarts.
3. Status: {"action":"status","job_id":"<job_id>"}. Returns queued/running/succeeded/failed/interrupted, timestamps, commit, and installer log tail when applicable.

Do not start install until pull succeeds. A dirty checkout, changed origin/branch, divergent history, concurrent job, or mismatching commit is rejected. Pull uses fast-forward only and never resets or discards local work.

The current installer applies PHP/Python files and performs its existing rollback checks. The worker adds a post-install round-trip health check. A failed post-install health check is reported as failed; it does not automatically roll back an otherwise successful installation. Inspect logs before retrying.

Job records survive worker restart. In-flight records become interrupted rather than falsely reporting success. This installer does not update/restart the deployment worker itself on routine deployments. Changes to deploy_manager.py or its unit/bootstrap need a deliberate manual bootstrap again; normal bridge.php/diagnostic_service.py changes use the remote install step.

## Validation performed

10 local tests passed: pull/install/status success, commit mismatch rejection, dirty checkout rejection, installer failure reporting, invalid request rejection, origin mismatch rejection, concurrent-job rejection, divergence rejection, failed health reporting, interrupted-job recovery.

Python parsing, Bash syntax and PHP tree-sitter syntax parsing passed. A PHP runtime is not installed in the build environment; actual php -l and live Apache/systemd checks run in the existing server installer. No live deployment was attempted.

