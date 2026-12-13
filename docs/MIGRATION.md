> Migration completed and verified on 13 December 2026. The one-time setup-environments.sh script is retired. The initial activation instructions below are historical. The routine test pipeline now checks only install-bridge.sh and install-deploy.sh.

# Development, live and shared secrets

Source update: 13 December 2026. Saving these files does not perform server migration.

## Layout

- /srv/apps/<project>: live checkout and its existing runtime data.
- /srv/dev/<project>: independent development checkout of the same upstream and branch.
- /srv/secrets/<application>: one physical secrets directory, outside Git.
- /etc/blacksheep-bridge/paths.env: shared BLACKSHEEP_SECRETS_ROOT setting.

setup-environments.sh creates missing development clones from the local live repositories, without needing network access or changing existing development work. It moves the existing secrets directory without changing credential values. /srv/apps/secrets remains only a compatibility symlink to the central directory, not a second copy. Existing live runtime data remains in place. If both physical secrets directories already exist, the script stops without merging them.

## Initial activation

After committing and pushing this update, the OLD worker can pull it into the current live checkout once. Do not invoke the OLD install action for this transition. In server SSH, from /srv/apps/blacksheep-bridge, run:

    sudo bash setup-environments.sh

This prepares all three checkout pairs, central secrets, the schema-2 registry and the new worker. It runs the Bridge installer and checks real worker request/response readiness, avoiding the earlier stale-socket timing issue. The operation has not been run on the live server during development. Configuration backups go under var/backups/environments.*. The script can be rerun and stops on conflicting existing paths or dirty repositories. Existing dev clones are preserved rather than reset. It does not erase backups or old project data.

## API after migration

All deployment requests use the existing endpoint and header. projects/status remain read-only. Requests selecting a changing operation must specify its environment:

    {"action":"pull","project":"blacksheep-bridge","environment":"dev"}
    {"action":"test","project":"blacksheep-bridge","environment":"dev","commit":"FULL_COMMIT_FROM_PULL"}
    {"action":"install","project":"blacksheep-bridge","environment":"live","commit":"SAME_TESTED_COMMIT"}

Poll status after each job. pull changes only /srv/dev. test runs the Python suite, PHP lint and shell syntax checks in that checkout, then records success for that exact commit. install requires that receipt, checks clean matching repositories, promotes with fast-forward only, runs the live installer and checks health. A failure attempts to restore the previous live commit and reapply its installer; the job reports rollback success or failure. Runtime data is preserved. Promotion is not atomic; there can be a short interval during source update/restart.

Only Bridge has an installer/test pipeline. Blacksheep Systems and Speakify have independent dev/live copies and support dev pulls/status; their own application deployment and runtime credential-loading code are not changed by this Bridge update. Their GitHub SSH authentication failures still need correction. All applications can use the common BLACKSHEEP_SECRETS_ROOT setting, but each application must consume it. This update changes the Bridge consumers and supplies the central location.

No development web endpoint, service instance or database is provisioned. Dev is an independent source-and-test checkout; no production writes are made by the test suite. Tests run trusted repository code under the worker's existing root account; this is not an OS sandbox.

Changes to the deployment worker, worker unit or bootstrap itself are refused by routine live install and require manual SSH promotion/bootstrap. Historical jobs may have no environment field. The initial migration is a manual operation because it replaces its own worker. Do not run setup-environments.sh through that worker.

Validation: 24 local tests passed, including dev/live separation, exact promotion, missing test receipts, dirty working trees, worker update refusal, installer/health rollback, runtime preservation and traces. PHP parser syntax and shell/embedded Python syntax checks passed. Real PHP lint, Apache, systemd and server migration are performed on the server during initial activation.
