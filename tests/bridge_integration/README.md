# Bridge DEV integration tests

Changes are individual repository files. No patch extraction step is needed.

Local validation: 29 passed; 11 tests deferred (5 Unix socket, 6 DEV HTTPS). PHP/MySQL checks and interactive OAuth login must run on DEV.

From the repository root, run local checks:

    python3 -m unittest discover -s tests/bridge_integration -p 'test_*.py' -v

After commit/push and DEV pull/install, run:

    bash tests/bridge_integration/run-dev-tests.sh /absolute/path/to/dev/blacksheep-bridge

The runner verifies the exact DEV HTTPS instance, checks PHP syntax, and uses the deployed source. It does not install or reload services. To run the database test, provide dedicated disposable bridge_test_* database credentials and BRIDGE_RUN_DB_TESTS=yes. Google sign-in, consent and authenticated oauth_status remain the final interactive verification.

Installer HTTPS behavior: updates one existing enabled DEV TLS vhost; preserves certificate directives; backs up and restores original configuration on installer failure. Stops on conflicting aliases or ambiguous vhosts. Production HTTPS configuration is not supported by this DEV-only change.
