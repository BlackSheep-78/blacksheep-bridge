"""Authorization boundary for DEV service operations."""
from service_control import ACTIONS, DEV_UNITS

def validate(request, *, authorized=False):
    if not authorized:
        raise PermissionError("Service-control authorization required")
    if not isinstance(request, dict) or set(request) != {"environment", "action", "unit"}:
        raise ValueError("Expected environment, action and unit")
    if request["environment"] != "dev":
        raise PermissionError("DEV service operations only")
    if request["action"] not in ACTIONS or request["unit"] not in DEV_UNITS:
        raise ValueError("Unsupported service operation")
    return request["action"], request["unit"]
