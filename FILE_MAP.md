# Blacksheep Bridge — current application files

| Path | Purpose |
| --- | --- |
| public/index.php | Configured API entry point; connects to this installation's sockets only. |
| templates/response.php | HTML response template. |
| services/diagnostic_service.py | Local diagnostic worker. |
| services/deploy_manager.py | Local pull/test/install/status executor and project registry. |
| deploy/blacksheep-bridge.service | Diagnostic unit template; bootstrap substitutes its own root. |
| deploy/blacksheep-deploy.service | Deployment unit template; bootstrap substitutes its own root. |
| install-deploy.sh | Manual bootstrap: --environment NAME --url URL. Generates only this installation's config. |
| install-bridge.sh | Applies this installation's diagnostic service and Apache route using local config. |
| test_deploy.py | Independent-instance tests, including a real worker process test when Unix sockets are permitted. |
| var/config/instance.json | Generated, untracked, root-owned instance configuration. |
| var/run/ | This installation's diagnostic and deployment sockets. |
| var/jobs/ | This installation's jobs, locks and exact-commit test receipts. |
| docs/MIGRATION.md | Current activation instructions and validation limits. |

Source saved on 13 December 2026. Revised source has not yet been activated or API-tested on the user's server. Earlier shared-worker test results do not validate this design.

Configured URLs: http://dev.bridge.blacksheep-node-c04fe.com/ and http://live.bridge.blacksheep-node-c04fe.com/. Both serve public/index.php at the hostname root. The live hostname requires DNS pointing to the server.
