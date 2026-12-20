"""
The path of a request as the app's routes see it, for the middlewares that pick out certain routes:
the health probes (health/probes.py) and the documentation pages (security_headers_middleware.py).
"""

from starlette.types import Scope


def route_path(scope: Scope) -> str:
    """
    The request's path without the app's root path. Behind a proxy that serves the app under
    APP_ROOT_PATH (say /api), a probe can arrive as /api/livez/; like Starlette's own routing, the
    prefix is taken off before the path is compared.
    """
    path: str = scope["path"]
    root_path: str = scope.get("root_path", "")
    if root_path and path.startswith(root_path):
        return path[len(root_path) :]
    return path
