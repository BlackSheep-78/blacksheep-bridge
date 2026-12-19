"""Service manager owns execution and state; Bridge owns authorization."""
from service_control_policy import validate
from service_control import execute

def handle(request, *, authorized=False, runner=None):
    action, unit = validate(request, authorized=authorized)
    return execute(action, unit, **({"runner": runner} if runner else {}))
