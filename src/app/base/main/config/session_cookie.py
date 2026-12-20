"""
The session cookie's name (docs/plans/17-security.md, Step 2a; Decision 52; SEC.D2.AT.J1.A1).

A browser accepts a cookie whose name starts with `__Host-` only if it is `Secure` (sent over
HTTPS only), has `Path=/` and no `Domain`. So a `__Host-` session cookie can never travel over
plain HTTP, where anyone on the same network could read it, and a neighbouring subdomain (say a
hacked blog.example.com) can't set or overwrite it. OWASP's Session Management cheat sheet
recommends the prefix for session cookies.

A browser also refuses a `__Host-` cookie that isn't `Secure`, and development runs on plain
http://localhost with COOKIE_SECURE=false. So the prefix follows COOKIE_SECURE (Decision 52):
- Secure (production, which the production safety check holds to COOKIE_SECURE=true and
  COOKIE_PATH=/): `__Host-` + COOKIE_NAME, `__Host-auth_token` by default.
- Not Secure (a laptop): COOKIE_NAME as it is, `auth_token` by default.

Every place that names the cookie (the cookie middleware, the routes' cookie scheme and the
CookieName the session code reads) asks this function, so they always agree.
"""

from typing import Final

from app.base.main.config.settings import CookieSettings

HOST_PREFIX: Final[str] = "__Host-"


# The CSRF token's cookie (docs/plans/17-security.md, Step 2c; Decision 57), named to pair with
# the session cookie's `auth_token`.
CSRF_COOKIE_NAME: Final[str] = "csrf_token"


def session_cookie_name(cookie_settings: CookieSettings) -> str:
    """The name the session cookie is sent and read under: `__Host-` in front when it is Secure."""
    return _with_host_prefix_when_secure(cookie_settings.NAME, cookie_settings)


def csrf_cookie_name(cookie_settings: CookieSettings) -> str:
    """
    The CSRF token's cookie name, by the same rule: in production a neighbouring subdomain can't
    plant a token cookie, because a browser accepts a __Host- cookie only from this host.
    """
    return _with_host_prefix_when_secure(CSRF_COOKIE_NAME, cookie_settings)


def _with_host_prefix_when_secure(name: str, cookie_settings: CookieSettings) -> str:
    if cookie_settings.SECURE:
        return f"{HOST_PREFIX}{name}"
    return name
