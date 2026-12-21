"""
The CSRF token route, `GET /api/v1/account/csrf-token/` (docs/plans/17-security.md, Step 2c;
Decision 57; SEC.D2.AT.J1.A2).

Step 1 of the contract every client follows: get a token here, then send it back in the
`X-CSRF-Token` header on every POST, PUT, PATCH and DELETE. The backend sets the contract; any
client (a frontend on any origin, curl, Swagger UI, a mobile app) can follow it, because the token
comes in the response body, and no client ever needs to read a cookie.

It answers with the client's current token while that's still good for its session, or a fresh
one, and sets the token's cookie to the same value every time.
"""

from typing import Final

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel

from app.base.inbound.http.csrf.protection import CsrfProtection
from app.base.inbound.http.errors.openapi_responses import SERVER_ERROR_RESPONSES

_PREFIX: Final[str] = "/api/v1/account"
_PATH: Final[str] = "/csrf-token/"
# The whole path, for the OpenAPI document's description of the header (openapi.py).
CSRF_TOKEN_ROUTE: Final[str] = _PREFIX + _PATH


class CsrfTokenResponse(BaseModel):
    csrf_token: str


def make_csrf_token_router(protection: CsrfProtection) -> APIRouter:
    router = APIRouter(prefix=_PREFIX, tags=["Account"], responses=SERVER_ERROR_RESPONSES)

    @router.get(
        _PATH,
        description=(
            "A CSRF token for this client. Send it back in the X-CSRF-Token header on every POST, PUT, "
            "PATCH and DELETE. Logging in or out hands out a fresh one, in that response's "
            "X-CSRF-Token header."
        ),
    )
    async def get_csrf_token(request: Request, response: Response) -> CsrfTokenResponse:
        token = protection.current_or_new_token(request.cookies)
        response.headers.append("set-cookie", protection.set_cookie_header(token))
        return CsrfTokenResponse(csrf_token=token)

    return router
