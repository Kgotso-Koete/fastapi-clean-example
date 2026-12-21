"""
Wiring the CSRF check into the cookie app (docs/plans/17-security.md, Step 2c; Decisions 6, 54 to
57; SEC.D2.AT.J1.A2).

make_app calls setup_csrf once, just after the session cookie's middleware, so the check sits
right outside it (Decision 56) and sees the session cookie each response sets or deletes. It adds
two things, both in base's inbound/http/csrf/: the middleware, and the token route
`GET /api/v1/account/csrf-token/`. They share one CsrfProtection, built here from the settings:
- the signing key, derived from the pepper under its own label (token_signer.py);
- the cookie names, `__Host-` in front when COOKIE_SECURE=true (session_cookie.py);
- how to read the session id out of the session cookie (below).

make_app also builds the app from CsrfDocumentedFastAPI (below) rather than FastAPI, so the OpenAPI
document declares the CSRF header (Decision 58).

Delete this file, its line in make_app, the class name there (back to FastAPI) and the csrf/
folder, and the app is as it was.
"""

from collections.abc import Callable
from typing import Any

import jwt
from fastapi import FastAPI

from app.base.inbound.http.csrf.middleware import CsrfMiddleware
from app.base.inbound.http.csrf.openapi import declare_csrf_header
from app.base.inbound.http.csrf.protection import CsrfProtection
from app.base.inbound.http.csrf.router import make_csrf_token_router
from app.base.inbound.http.csrf.token_signer import CsrfTokenSigner
from app.base.main.config.session_cookie import csrf_cookie_name, session_cookie_name
from app.base.main.config.settings import CookieSettings, CsrfSettings, JwtSettings, PasswordHasherSettings
from app.base.outbound.auth_ctx.jwt_processor import JwtProcessor


class CsrfDocumentedFastAPI(FastAPI):
    """
    FastAPI, whose OpenAPI document also declares the CSRF header on every write (Decision 58), so
    Swagger UI can send it and client generators know it's needed (inbound/http/csrf/openapi.py).

    FastAPI builds the document the first time /openapi.json is asked for, keeps it, and builds it
    again whenever the routes change; the header is added each time, so it can't go missing.
    Overriding the method in a class is the typed way to do this: FastAPI's documented recipe,
    `app.openapi = my_function`, is refused by mypy ("Cannot assign to a method").
    """

    def openapi(self) -> dict[str, Any]:
        document = super().openapi()
        # Safe to run on the kept document every time: a second run changes nothing more.
        declare_csrf_header(document)
        return document


def setup_csrf(
    app: FastAPI,
    *,
    csrf_settings: CsrfSettings,
    cookie_settings: CookieSettings,
    jwt_settings: JwtSettings,
    password_hasher_settings: PasswordHasherSettings,
) -> None:
    protection = CsrfProtection(
        signer=CsrfTokenSigner(secret=password_hasher_settings.PEPPER.encode()),
        session_cookie_name=session_cookie_name(cookie_settings),
        session_id_of=make_session_id_reader(jwt_settings),
        cookie_name=csrf_cookie_name(cookie_settings),
        cookie_secure=cookie_settings.SECURE,
        cookie_samesite=cookie_settings.SAMESITE,
    )
    # CSRF_ENABLED=false (Decision 55) leaves the middleware in place doing nothing, and the route
    # still answers, so a client written against the contract works either way.
    app.add_middleware(CsrfMiddleware, protection=protection, enabled=csrf_settings.ENABLED)
    app.include_router(make_csrf_token_router(protection))


def make_session_id_reader(jwt_settings: JwtSettings) -> Callable[[str], str | None]:
    """
    Reads the session id out of the session cookie (a signed JWT), checking its signature but not
    its expiry, or None if it isn't one of ours.

    Not JwtProcessor.decode_session_id, which also refuses an expired token: the CSRF token is tied
    to the session, not to its idle timer. A session that has just idled out keeps its id here, so a
    write with its token passes this check and gets the route's usual 401, which tells a frontend
    to log the user in again, rather than a 403 that looks like an attack.
    """

    def read_session_id(session_cookie: str) -> str | None:
        try:
            payload = jwt.decode(
                session_cookie,
                key=jwt_settings.SECRET,
                algorithms=[jwt_settings.ALGORITHM],
                options={"verify_exp": False},
            )
        except jwt.PyJWTError:
            return None
        session_id = payload.get(JwtProcessor.SESSION_ID_CLAIM)
        return session_id if isinstance(session_id, str) else None

    return read_session_id
