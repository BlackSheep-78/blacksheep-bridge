# Current installation procedure

See docs/MIGRATION.md for the schema-4 file/Git API update and complete activation commands. Dev uses --profile authoring; live uses --profile deployment. Both run the same code, with separate local configurations and workers.

URLs:
- http://dev.bridge.blacksheep-node-c04fe.com/
- http://live.bridge.blacksheep-node-c04fe.com/

New actions require the management token header. New source has been validated locally but is not yet activated or acceptance-tested on the server.


## Clone an existing GitHub repository

POST JSON to the selected dev or live instance with the deployment token in
`X-Bridge-Deploy-Token`:

```json
{"action":"clone_repository","project":"blacksheep-bridge","owner":"BlackSheep-78","name":"blacksheep-core"}
```

Poll `status` on `project=blacksheep-bridge` using the returned `job_id`.
The job verifies the authorized GitHub account owns the repository and has admin
permission, generates an environment-specific SSH deploy key, adds it to GitHub,
clones the default branch into the configured instance root, and atomically
registers the checkout. The running registry refreshes without a restart.
Deployment-profile clone keys are read-only; authoring keys allow pushes.
No arbitrary URL, destination path, shell command, or credentials are accepted
in the request. Existing folders, registrations and key paths are refused.
The repository must already have a commit. No GitHub repository is created.

Prerequisites are the existing protected GitHub credential and verified GitHub
known-hosts file used by repository creation. Partial failures preserve resources
and record completed steps in job status; inspect before retrying. This operation
does not run installers, configure Apache/DNS, or change application data.

Existing instances need an install/bootstrap of this Bridge revision to refresh
permissions before discovery advertises `clone_repository`. Updating source alone
does not enable it in an already running worker.
