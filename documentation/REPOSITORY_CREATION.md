# GitHub repository creation through Bridge

Authoring instances support asynchronous repository creation:

```json
{
  "action": "create_repository",
  "project": "blacksheep-bridge",
  "owner": "BlackSheep-78",
  "name": "blacksheep-storm",
  "private": true,
  "description": "Storm application"
}
```

Poll the usual `status` action with the returned job ID and the Bridge project.
The job creates the GitHub repository, a dedicated passwordless SSH deploy key
with write access, a local checkout, and its Bridge project registration.
Private visibility is the default. The owner must match the authenticated GitHub
user; organization creation is not supported. No shell command, credential,
clone URL, arbitrary filesystem path, or initial source file is accepted in the
request. Website/vhost setup is a separate step.

## One-time server authorization

Create a fine-grained GitHub personal access token for the owning account with
repository Administration write permission and repository access covering the
new repositories. Repository creation and deploy-key administration require
account authorization; a repository SSH key cannot perform those tasks.
This credential has broader administrative reach than the individual deploy
keys. Ordinary Git operations on each checkout use only its own deploy key.

Official documentation:
- https://docs.github.com/en/rest/repos/repos#create-a-repository-for-the-authenticated-user
- https://docs.github.com/en/rest/deploy-keys/deploy-keys#create-a-deploy-key

Store the token as a root-owned regular file with mode 600 at
`<configured secrets_root>/blacksheep-bridge/github-token`. Do not send it through
the Bridge API, paste it into chat/email, put it in a repository, or pass it as a
command-line argument. Use a hidden prompt over SSH. Never log the token.
The API refuses insecure file permissions and credential symlinks.

The instance must already have the verified GitHub host-key file
`~/.ssh/github-verified-ed25519`, as configured during the Bridge deploy-key
setup. New per-repository SSH keys are stored in the protected Bridge secret
directory under `repository-keys`. Strict host checking remains enabled.

## Results and failures

On success, job fields include `repository_url`, `project_created`, `branch`,
`deploy_key_added`, and `repository_registered`. The new project is immediately
available through `projects`; a worker restart is not required for registration.

Existing project directories and existing key paths are never overwritten.
If GitHub repository creation succeeds but a later step fails, the job retains
its successful checkpoints. The repository and any newly created key/checkout
are preserved for inspection. The operation never deletes a GitHub repository
or rolls back by deleting user files. Inspect a failed job before retrying;
creation is not a general-purpose adoption or repair operation.

Install this Bridge change via the normal exact-commit internal-test and install
workflow. The independent worker updater refreshes configuration permissions.
