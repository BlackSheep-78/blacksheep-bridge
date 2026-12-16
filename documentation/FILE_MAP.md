# Blacksheep Bridge files

| Path | Purpose |
| --- | --- |
| public/index.php | Configured API entry point, discovery and permitted management-action forwarding. |
| templates/response.php | HTML response template. |
| services/diagnostic_service.py | Local diagnostic worker. |
| services/deploy_manager.py | Per-instance permissions, registry, asynchronous Git/install jobs and source API routing. |
| services/file_access.py | Bounded source-file operations with no symlink traversal and version-checked atomic writes. |
| deploy/blacksheep-bridge.service | Diagnostic unit template. |
| deploy/blacksheep-deploy.service | Management worker unit template. |
| install-deploy.sh | Per-instance bootstrap; requires --environment, --profile and --url. |
| install-bridge.sh | Applies this installation's diagnostic service and Apache route from config. |
| test_deploy.py | Independent-instance and worker tests. |
| test_files.py | Source file, Git authoring and permission-boundary tests. |
| var/config/instance.json | Generated, untracked, root-owned schema-4 configuration and permissions. |
| var/run/ | This installation's diagnostic and management sockets. |
| var/jobs/ | Local jobs, locks and exact-commit test receipts. |
| docs/MIGRATION.md | Current protocol, limits, activation commands and validation status. |

No obsolete bridge.php entry point remains in the project root or public folder. Both configured hostnames serve public/index.php at their root. This source update is not yet activated on the server.
