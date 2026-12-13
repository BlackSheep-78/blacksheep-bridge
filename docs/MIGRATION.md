# Dev worker and endpoint — 13 December 2026

The deployment worker now executes services/deploy_manager.py from /srv/dev/blacksheep-bridge. Its registry, socket and job records also live under that checkout's ignored var/ directory. Existing live job records are retained on disk but are not loaded by the new worker.

The dev API is http://dev.bridge.blacksheep-node-c04fe.com/; the live diagnostic API remains /openai/bridge. Both use public/index.php. Dev uses its own blacksheep-bridge-dev diagnostic service, socket and Apache configuration. Deployment requests are accepted by the dev entry point only. Credentials remain in /srv/secrets. Explicit environment=live still means promotion of a successfully tested commit; running the worker in dev does not remove that existing capability.

After pushing from the synced laptop checkout, bootstrap once over SSH:

```sh
cd /srv/dev/blacksheep-bridge
 git pull --ff-only
sudo bash install-deploy.sh
```

This installs the dev diagnostic endpoint and replaces the deployment worker unit with the dev executable. It does not promote source into /srv/apps or restart the live diagnostic service. The existing live endpoint continues running its currently installed code until a separate live promotion. Never invoke this bootstrap through the worker itself.

Use http://dev.bridge.blacksheep-node-c04fe.com/ for authenticated projects, pull, test, install and status requests. Pull and test require environment=dev; install requires environment=live and a receipt for the exact commit. Poll each job. Old live code may still advertise the old deployment URL until updated.

The one-time setup-environments.sh script remains retired. Do not rerun it.

Validation: 25 Python tests passed; shell syntax, embedded Python syntax and Python compilation passed locally. PHP runtime, Apache, systemd and the server were not available locally. PHP lint and endpoint checks run during the server bootstrap before it reports success.

The development hostname must resolve to the server through DNS. This change installs an HTTP virtual host only; DNS and HTTPS certificate setup are not performed or verified here. Loopback health checks supply the dev Host header and therefore do not verify public DNS.
