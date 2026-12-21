"""
Declaring the CSRF header in the OpenAPI document (docs/plans/17-security.md, Step 2c; Decisions 57
and 58; SEC.D2.AT.J1.A2).

The backend sets the CSRF contract (Decision 57): every POST, PUT, PATCH and DELETE carries the
token in the `X-CSRF-Token` header. The OpenAPI document at /openapi.json is the backend's published
description of its API, so it says so too. Two readers rely on that:
- Swagger UI, at /docs in development. It sends a header only when the document declares it as a
  "security scheme"; the scheme then gets a box in its Authorize dialog, and Swagger sends what's
  typed there on every request that lists the scheme. Without this, every write tried in Swagger
  gets 403.
- Client generators (the tools that write a frontend's API client from the document), which learn
  from it which header each request needs.

In OpenAPI an operation's `security` is a list of choices, each one a set of things to send
together: `[{"APIKeyCookie": [], "CsrfToken": []}]` means "the session cookie and the header". So
the header joins each choice an operation already has, rather than being offered as another choice
("the cookie or the header" would be wrong).

The document only describes the check; the CSRF middleware does the checking. It's declared even
with CSRF_ENABLED=false, as the token route still answers then: the contract stays the same, and
sending the header to an app whose check is off does no harm.
"""

from typing import Any, Final

from app.base.inbound.http.csrf.protection import CSRF_HEADER, SAFE_METHODS
from app.base.inbound.http.csrf.router import CSRF_TOKEN_ROUTE

# The scheme's name in the document's components, and in each write's `security`.
CSRF_SECURITY_SCHEME: Final[str] = "CsrfToken"

# The operations a path can hold in OpenAPI, as its keys (lower case). A path's other keys, such as
# `parameters` or `summary`, aren't operations and are left alone.
_OPERATIONS: Final[frozenset[str]] = frozenset({"get", "put", "post", "delete", "options", "head", "patch", "trace"})

# What Swagger UI shows next to the header's box in its Authorize dialog.
_DESCRIPTION: Final[str] = (
    f"A CSRF token, needed on every POST, PUT, PATCH and DELETE. Get one from GET {CSRF_TOKEN_ROUTE} and "
    f"paste it here. Logging in or out hands out a fresh one, in that response's {CSRF_HEADER} header: "
    "paste that one in its place."
)


def declare_csrf_header(document: dict[str, Any]) -> None:
    """
    Adds the CSRF header to an OpenAPI document, in place: the scheme itself, and the scheme on
    every write. Running it again on the same document changes nothing more.
    """
    schemes = document.setdefault("components", {}).setdefault("securitySchemes", {})
    schemes[CSRF_SECURITY_SCHEME] = {
        "type": "apiKey",
        "in": "header",
        "name": CSRF_HEADER,
        "description": _DESCRIPTION,
    }

    for path_item in document.get("paths", {}).values():
        for key, operation in path_item.items():
            # The same rule as the middleware: anything but a safe method is a write.
            if key not in _OPERATIONS or key.upper() in SAFE_METHODS:
                continue
            # No security yet (logging in, signing up) is one empty choice: "send nothing".
            choices = operation.get("security") or [{}]
            for choice in choices:
                choice.setdefault(CSRF_SECURITY_SCHEME, [])
            operation["security"] = choices
