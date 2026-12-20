"""
Which requests are the health probes (router.py), for the middlewares that let them through.

Docker, Kubernetes or a load balancer asks /livez/ and /healthz/ every few seconds and reads the
answer as the app's health: a failed /livez/ gets the container restarted, a failed /healthz/
takes it out of the load balancer. So a probe is never refused for anything but its own check:
the request limits don't count it (docs/plans/17-security.md, Decision 39) and the overload
guard lets it through a full process (Decision 42).
"""

from typing import Final

from starlette.types import Scope

from app.base.inbound.http.route_path import route_path

_HEALTH_PROBES: Final[frozenset[str]] = frozenset({"/livez/", "/healthz/"})


def is_health_probe(scope: Scope) -> bool:
    """Whether this request is for /livez/ or /healthz/, under the app's root path if it has one."""
    return route_path(scope) in _HEALTH_PROBES
