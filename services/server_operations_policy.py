"""Pure policy boundary for DEV server operations.

Caller authentication and project permission must be enforced by the Bridge API
before this policy is invoked. This module grants no privileges.
"""
from services.server_operations import COMMANDS

def validate_request(request, *, authorized=False):
    if not authorized:
        raise PermissionError("Authenticated server-operations permission required")
    if not isinstance(request, dict) or set(request) != {"environment", "operation"}:
        raise ValueError("Expected environment and operation only")
    if request["environment"] != "dev":
        raise PermissionError("LIVE server operations forbidden")
    operation = request["operation"]
    if not isinstance(operation, str) or operation not in COMMANDS:
        raise ValueError("Operation not allowlisted")
    return operation
