"""
The password-reset routes (docs/plans/17-security.md, Step 4b; SEC.D4.US.J1.A1).

Two steps, as on most sites:
1. POST /account/password-reset/ with an email address: if an active account has it, a link goes
   to that address. The answer is 204 either way, so nobody can use it to learn which addresses
   have accounts.
2. POST /account/password-reset/confirm/ with the link's token and a new password: the password
   changes, and every session of that account is logged out.

Neither needs a login (the user has forgotten their password), and both are behind the CSRF check
and the request limits like every other write.
"""

from inspect import getdoc
from typing import Annotated, Any, Final

from dishka import FromDishka
from dishka.integrations.fastapi import inject
from fastapi import APIRouter, Body, status

from app.base.core.commands.request_password_reset import RequestPasswordReset, RequestPasswordResetRequest
from app.base.core.commands.reset_password import ResetPassword, ResetPasswordRequest
from app.base.core.common.exceptions import BusinessTypeError
from app.base.inbound.http.errors.callbacks import log_info
from app.base.inbound.http.errors.router import make_error_aware_router
from app.base.inbound.http.errors.rules import HTTP_503_SERVICE_UNAVAILABLE_RULE
from app.base.outbound.adapters.exceptions import PasswordHasherBusyError
from app.base.outbound.exceptions import StorageError

# Sample request bodies shown in Swagger (/docs); see sign_up.py for why the values are chosen by
# hand. The email is the seeded peter-parker's (scripts/seed_db.py). The token has a real token's
# shape (43 URL-safe characters) but was never issued, so it answers "This link is invalid or has
# expired.": a real one only ever arrives by email.
PASSWORD_RESET_EXAMPLES: Final[dict[str, Any]] = {
    "request_reset": {
        "summary": "Ask for a password-reset link",
        "value": {"email": "peter.parker@dailybugle.com"},
    },
}
PASSWORD_RESET_CONFIRM_EXAMPLES: Final[dict[str, Any]] = {
    "confirm_reset": {
        "summary": "Set a new password with the link's token",
        "value": {"token": "Xq3v9-ExampleTokenFromTheEmailLink_7aQ2LmZ0", "new_password": "SpideySense2026!"},
    },
}


def make_password_reset_router() -> APIRouter:
    router = make_error_aware_router(on_error=log_info)

    @router.post(
        "/password-reset/",
        error_map={
            # Text that isn't an email address (it says nothing about which accounts exist).
            BusinessTypeError: status.HTTP_400_BAD_REQUEST,
            StorageError: HTTP_503_SERVICE_UNAVAILABLE_RULE,
        },
        status_code=status.HTTP_204_NO_CONTENT,
        description=getdoc(RequestPasswordReset),
    )
    @inject
    async def request_password_reset(
        request: Annotated[RequestPasswordResetRequest, Body(openapi_examples=PASSWORD_RESET_EXAMPLES)],
        handler: FromDishka[RequestPasswordReset],
    ) -> None:
        await handler.execute(request)

    @router.post(
        "/password-reset/confirm/",
        error_map={
            # A token that doesn't work, whatever the reason, or a new password that breaks the
            # password rules.
            BusinessTypeError: status.HTTP_400_BAD_REQUEST,
            # The database, or the store holding the login counts, can't be reached.
            StorageError: HTTP_503_SERVICE_UNAVAILABLE_RULE,
            PasswordHasherBusyError: HTTP_503_SERVICE_UNAVAILABLE_RULE,
        },
        status_code=status.HTTP_204_NO_CONTENT,
        description=getdoc(ResetPassword),
    )
    @inject
    async def reset_password(
        request: Annotated[ResetPasswordRequest, Body(openapi_examples=PASSWORD_RESET_CONFIRM_EXAMPLES)],
        handler: FromDishka[ResetPassword],
    ) -> None:
        await handler.execute(request)

    return router
