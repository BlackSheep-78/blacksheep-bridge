# Direct-checkout migration

This update supersedes earlier JSON-discovery and template attachments. Core remains planned and is not required for the bridge to run. The project manifest records the future Core link without trying to load a nonexistent Core.

## Revised folder design — 12 December 2026

This design supersedes the single-checkout workflow below. Implementation is pending: the emailed installers and deployment worker still pull directly into /srv/apps. Do not treat those scripts as implementing this separation.

| Purpose | Root | Project copies |
| --- | --- | --- |
| Live applications | /srv/apps | blacksheep-bridge, blacksheep-systems, speakify |
| Development and testing | /srv/dev | blacksheep-bridge, blacksheep-systems, speakify |

Each project has two independent Git checkouts of the same upstream repository, with the same project directory name under each root. Existing live application paths stay under /srv/apps. Development edits and tests run under /srv/dev.

Development web endpoints must point only to the development project's public directory, with separate access, service instances, configuration, databases and writable runtime data. Never point development at live databases or reuse production write credentials. Keep credentials outside Git. Existing live secrets remain at their currently configured location until an explicit migration changes it.

Deployment must promote the exact tested commit to the corresponding live project; pulling live source is a deployment action, not a development action. Record the previous live commit and preserve runtime data. Verify health after deployment and define rollback before enabling this workflow.

Required implementation changes: register development and live paths separately; make environment selection explicit in worker jobs/status; prevent routine development pulls from targeting live paths; update bootstrap, installers, service/web configuration and tests. Bridge self-updates require special handling because its worker manages deployment. The older execution steps below remain historical and must be revised before use with this design.

## Laptop: stage the new layout before replacing moved files

Run in the existing repository (Git Bash on Windows). Stop on any error.

```sh
mkdir -p public templates services deploy docs
git mv bridge.php public/bridge.php
git mv diagnostic_service.py services/diagnostic_service.py
git mv deploy_manager.py services/deploy_manager.py
git mv blacksheep-bridge.service deploy/blacksheep-bridge.service
git mv blacksheep-deploy.service deploy/blacksheep-deploy.service
```

Save the individually emailed attachments into the paths listed in the email. New directories must already exist. In particular response.php goes in templates, and each service unit goes in deploy. The paths in the email are authoritative; email attachment names do not preserve folders.

```sh
python3 -m unittest -q test_deploy.py
bash -n install-bridge.sh install-deploy.sh migrate-layout.sh
git add public/bridge.php templates/response.php services/diagnostic_service.py services/deploy_manager.py deploy/blacksheep-bridge.service deploy/blacksheep-deploy.service install-bridge.sh install-deploy.sh migrate-layout.sh blacksheep.json .gitignore test_deploy.py docs/MIGRATION.md
git commit -m "Run bridge directly from consolidated apps layout"
git push
```

Use python instead of python3 if that is the Python command installed on Windows. Do not ignore test failures. Do not repeat git mv commands if the old paths have already been renamed. Do not stage credentials or runtime files. There are no interactive diff commands in these steps.

## Server: one manual SSH migration

Use the existing server SSH session, not a local Windows terminal. Do not invoke this migration through the deployment API: it stops and relocates its own worker.

```sh
cd /root/projects/blacksheep-bridge
git pull --ff-only
sudo bash migrate-layout.sh
```

The script requires a clean checkout and an absent destination. It validates PHP and Python before stopping services, preserves the existing token, backs up system configuration, moves the checkout, repoints Apache and systemd, updates worker configuration and checks the API. On an error during the switch it attempts to restore previous paths and service configurations. Historical deployment records are retained. The final retirement step archives recognized old copies and legacy state; it does not delete the archive. Do not erase the archive until post-migration tests have passed.

After MIGRATION COMPLETE:

```sh
cd /srv/apps/blacksheep-bridge
```

Tell the assistant migration completed. It should verify discovery JSON, HTML templates, diagnostics, remote pull and remote install using the token from Blacksheep_Bridge_Reference.txt. Token value and public /openai/bridge URL remain unchanged.

## Live layout

- public/bridge.php: API/controller, JSON by default; view=html selects the external presentation template for the same response.
- templates/response.php: human interface, no application decision logic.
- services/: Python sources used directly by systemd.
- deploy/: versioned unit definitions; systemd still needs its installed configuration entries.
- var/: Git-ignored runtime data, deployment configuration/jobs, sockets and protected backups. Preserve during updates.
- /srv/apps/secrets/blacksheep-bridge/token: existing single shared credential, outside Git.

Routine updates are remote pull and install. The install configures paths/restarts diagnostics/checks health; it does not copy application source. Changes to the deployment worker itself still require install-deploy.sh via SSH. Core-based platform orchestration is a later task. Temporary HTTP deployment remains explicitly enabled. Pulling live source is not atomic; the one-time move causes a brief interruption.

Local validation covers shell syntax and deployment-worker tests. Server preflight performs PHP syntax validation; real systemd/Apache migration requires the target server and has not been run before delivery.
