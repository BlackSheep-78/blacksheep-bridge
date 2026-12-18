"""Fail-closed entrypoint for authorized DEV server diagnostics.

The HTTP/worker adapter must verify the caller and pass authorized=True.
No caller-supplied executable, argument, file path, or environment is accepted.
"""
from services.server_operations import inspect
from services.server_operations_policy import validate_request

def handle(request, *, authorized=False, runner=None):
    operation = validate_request(request, authorized=authorized)
    kwargs = {"environment": "dev"}
    if runner is not None:
        kwargs["runner"] = runner
    return inspect(operation, **kwargs)
