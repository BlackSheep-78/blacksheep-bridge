> Source update — 13 December 2026: public/bridge.php is now public/index.php. The deployment worker executes from /srv/dev/blacksheep-bridge, with registry, jobs and sockets in its var/ directory. The dev API is http://dev.bridge.blacksheep-node-c04fe.com/, installed alongside live diagnostics. See docs/MIGRATION.md for the current procedure. The audit below is historical.

# Black Sheep Bridge — file map and audit

Latest cleanup: redundant root file `gitignore` moved to Trash after verifying every active rule is present in `.gitignore`. Earlier inventory/findings below are historical where they mention that redundant file.

Snapshot: 12 December 2026. Scope: files currently visible in the Google Drive project, plus documentation and source-reference inspection. Laptop, GitHub and live server contents were not inspected. No deployment, cleanup or source edits performed.

## Follow-up correction — 12 December 2026

The Drive .gitignore now includes /var/. The competing gitignore file remains for reference; no file was deleted. DEPLOYMENT.md now starts with a current-status notice and explicitly labels the old commands historical. Findings below record the initial audit; the missing runtime exclusion is resolved in Drive only. Laptop, GitHub and server copies remain unverified. Deployment and dev/live separation remain pending.

## Verified project inventory

| Path | Purpose / status | Source |
| --- | --- | --- |
| `.gitignore` | Git-recognized ignore file; lacks the /var/ exclusion present in gitignore. | [Open](https://drive.google.com/file/d/16QimqgoegN-gjBdCA22LZUjjnnFVz3Np/view?usp=drivesdk) |
| `blacksheep.json` | Project manifest; Core integration explicitly planned. | [Open](https://drive.google.com/file/d/1iaNFa_9sITBfj-P3NyT73t89L9Hl8Ypm/view?usp=drivesdk) |
| `deploy/blacksheep-bridge.service` | Diagnostic systemd unit. | [Open](https://drive.google.com/file/d/1lRMLVAfd4vorgzBUUsO8TKVucjAPH49b/view?usp=drivesdk) |
| `deploy/blacksheep-deploy.service` | Deployment worker systemd unit. | [Open](https://drive.google.com/file/d/1mDknf4RXYTaqiRFVA9d68svrrGsrDnbg/view?usp=drivesdk) |
| `DEPLOYMENT.md` | Older deployment instructions; superseded in material details by migration and current source. | [Open](https://docs.google.com/document/d/1oNdpntb48qFWzt19wTrRs63u2BysebfV/edit?usp=drivesdk&ouid=110285702391973638710&rtpof=true&sd=true) |
| `echo_service.py` | Legacy diagnostic source; differs from current service in default socket path. | [Open](https://drive.google.com/file/d/1kVk2IJqCVvCb6oMuj-Xj5to9q96G4IHa/view?usp=drivesdk) |
| `gitignore` | Candidate updated ignore file; contains /var/ exclusion, but filename lacks leading dot. | [Open](https://drive.google.com/file/d/1BmN0mXokgmyv-J12DN5bJizk4KYsgeqi/view?usp=drivesdk) |
| `install-bridge.sh` | Configure Apache and diagnostic service for /srv/apps/blacksheep-bridge. | [Open](https://drive.google.com/file/d/1USUOq4ZQjbFr0tUQBAfxgP4cxffPBYAi/view?usp=drivesdk) |
| `install-deploy.sh` | Manual SSH bootstrap/update of deployment worker; scans sibling Git projects. | [Open](https://drive.google.com/file/d/1gOFNl-7leKoARQCPFT353_Mc122C6gl1/view?usp=drivesdk) |
| `install.sh` | Legacy installer; expects old root-level source files and /opt layout. | [Open](https://drive.google.com/file/d/1orXwqiJ5tImaPstPPtJ_oU9OQVPjU5rR/view?usp=drivesdk) |
| `migrate-layout.sh` | One-time server relocation and legacy retirement; historical workflow, not dev/live separation. | [Open](https://drive.google.com/file/d/1UN8GDQ7koW8mxec0JvLd4-NJMMjIMEZN/view?usp=drivesdk) |
| `organize-bridge-files.sh` | Local layout helper; explicitly says not to include itself in git add. | [Open](https://drive.google.com/file/d/1bRNWKojV-nbY0cR7WXC10u_9J1d6Ie46/view?usp=drivesdk) |
| `public/bridge.php` | Public API/controller; forwards requests to internal Unix sockets; loads HTML template. | [Open](https://drive.google.com/file/d/1osKVkJUF0BvBi2z1MEKAgoL6UuRX8KqG/view) |
| `README.md` | Short project introduction. | [Open](https://docs.google.com/document/d/1_V6y0tPIp_hyuGIR_oZnjxV44gGtjuln/edit?usp=drivesdk&ouid=110285702391973638710&rtpof=true&sd=true) |
| `services/deploy_manager.py` | Deployment job worker and project registry; invokes install-bridge.sh. | [Open](https://drive.google.com/file/d/15m0FRX7gk5EG32uD1jfO4V0aCaADrnPv/view?usp=drivesdk) |
| `services/diagnostic_service.py` | Diagnostic service and allowed diagnostic commands. | [Open](https://drive.google.com/file/d/1HuhIrSLGg12WOFCcF3vceKoj-Cnz9Ihh/view?usp=drivesdk) |
| `templates/response.php` | HTML presentation template. | [Open](https://drive.google.com/file/d/1Tk3pwrMKZMu84k-JU5LS9bK9LO56lWa7/view?usp=drivesdk) |
| `test_deploy.py` | Deployment worker tests; imports services/deploy_manager.py. | [Open](https://drive.google.com/file/d/1oFp8GrZFd81tVY7f0KS-oX-kOGi3FJ2z/view?usp=drivesdk) |
| `docs/MIGRATION.md` | Newer design and migration history; dev/live separation explicitly pending. | [Open](https://drive.google.com/file/d/1rq-5DlTxWFd70nELh3hW_HqwWLCycqqz/view) |

Folders verified: public/, templates/, services/, deploy/, docs/. A .git/ metadata folder also exists; its internal objects were excluded from this source-file audit.

## Findings requiring attention

1. **Legacy files remain:** root install.sh and echo_service.py are still present alongside their replacements. They are not byte-identical copies. install.sh expects root-level bridge.php and blacksheep-bridge.service, which are absent from this inventory. Treat it as a legacy workflow, not the current installer. Retain until Git/server usage is checked, then archive or remove deliberately.
2. **Ignore-file naming conflict:** gitignore and .gitignore coexist. Content comparison shows gitignore adds a comment and /var/ exclusion; .gitignore does not contain that addition. Git uses .gitignore. Reconcile this before staging runtime files. No rename or overwrite was performed.
3. **Documentation conflict:** DEPLOYMENT.md describes the earlier /opt-era setup and separate deployment token. Current source uses /srv/apps/blacksheep-bridge and a shared token outside Git. docs/MIGRATION.md contains newer design guidance, but explicitly marks its older execution steps historical. Do not execute an instruction solely because it appears in the older guide.
4. **Planned versus implemented:** the design calls for independent /srv/dev and /srv/apps checkouts. Current installers, unit files and public PHP hard-code /srv/apps. The worker defaults to /srv/apps. Dev/live separation is not implemented by these files.
5. **Local helper:** organize-bridge-files.sh maps former flat files into the current folders and states it should remain local. It is not a runtime dependency.
6. **No other unexplained application files found** in the inventoried project folders. This does not establish that no copies exist elsewhere in Drive, email, GitHub, laptop or server.

## Verified source relationships

| Caller / configuration | Target | Meaning |
| --- | --- | --- |
| Apache config emitted by install-bridge.sh | public/bridge.php | Public /openai/bridge route |
| public/bridge.php | templates/response.php | HTML rendering |
| public/bridge.php | var/run/diagnostic/bridge.sock | Internal diagnostics |
| public/bridge.php | var/run/deploy/deploy.sock | Deployment requests |
| deploy/blacksheep-bridge.service | services/diagnostic_service.py | Diagnostic process |
| deploy/blacksheep-deploy.service | services/deploy_manager.py | Deployment process |
| services/deploy_manager.py | install-bridge.sh | Installation job |
| install-deploy.sh | install-bridge.sh; deploy/blacksheep-deploy.service | Bootstrap and worker setup |
| test_deploy.py | services/deploy_manager.py | Test target |
| blacksheep.json | ../blacksheep-core | Planned integration, not an installed dependency |

## Server paths described by current source — existence not verified

| Path | Purpose |
| --- | --- |
| /srv/apps/blacksheep-bridge | Current source's required live checkout |
| /srv/apps/blacksheep-bridge/var/config/deploy.json | Worker registry/configuration |
| /srv/apps/blacksheep-bridge/var/jobs | Persistent job records |
| /srv/apps/blacksheep-bridge/var/run | Internal sockets |
| /srv/apps/blacksheep-bridge/var/backups | Installer backups |
| /srv/apps/secrets/blacksheep-bridge/token | Shared credential outside Git; value not read for this audit |
| /etc/systemd/system/blacksheep-bridge.service | Installed diagnostic unit |
| /etc/systemd/system/blacksheep-deploy.service | Installed worker unit |
| /etc/apache2/conf-available/blacksheep-bridge.conf | Apache route configuration |
| /srv/dev/blacksheep-bridge | Planned separate development checkout |

## Maintenance

Update this map whenever a file is added, moved, renamed or retired. Mark observed files separately from intended server paths. Reconcile ignore rules and deployment documentation before the next deployment; verify actual Git and live-server state before retiring legacy files.



