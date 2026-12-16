# Blacksheep Bridge

Independent dev and live APIs with per-instance configuration and workers.

- Dev: browse and edit source files, review Git diffs, commit, push, pull, test and run configured installers.
- Live: pull and run configured installers; file editing, commits and pushes are disabled.
- File updates require the SHA-256 version returned by read; commits require the reviewed HEAD and snapshot.

See [docs/MIGRATION.md](docs/MIGRATION.md) for authentication, limits and activation instructions.


Existing repositories can be cloned and registered with `clone_repository` on either instance; see DEPLOYMENT.md.
