"""
POST /api/v1/account/delete/: deletes the caller's own account (docs/plans/17-security.md, Step 5d;
Decisions 79 and 80; SEC.D5.US.J1.A3, POPIA s24).

A POST to a verb path, like the reset's password-reset/confirm/, rather than a DELETE with a body,
which some proxies drop; and a write, so the CSRF check covers it.
"""

from inspect import getdoc
from typing import Annotated, Any, Final
from uuid import UUID

from dishka import FromDishka
from dishka.integrations.fastapi import inject
from fastapi import APIRouter, Body, Depends, status
from fastapi.responses import JSONResponse
from fastapi.security import APIKeyCookie
from pydantic import BaseModel, ConfigDict
from starlette.responses import Response

from app.base.core.common.authorization.exceptions import AuthorizationError
from app.base.core.common.exceptions import BusinessTypeError
from app.base.inbound.http.errors.callbacks import log_info
from app.base.inbound.http.errors.router import make_error_aware_router
from app.base.inbound.http.errors.rules import HTTP_503_SERVICE_UNAVAILABLE_RULE
from app.base.outbound.adapters.exceptions import PasswordHasherBusyError
from app.base.outbound.auth_ctx.exceptions import AuthenticationError, ReAuthenticationError
from app.base.outbound.auth_ctx.handlers.delete_my_account import (
    DeleteMyAccount,
    DeleteMyAccountRequest,
    SoleOwnedItemsError,
)
from app.base.outbound.exceptions import StorageError


class DeleteMyAccountRequestSchema(BaseModel):
    """The current password, and the box: also delete what I'm the last owner of."""

    model_config = ConfigDict(frozen=True)

    password: str
    delete_sole_owned: bool = False


class SoleOwnedItemSchema(BaseModel):
    kind: str
    id: UUID
    name: str


class SoleOwnedItemsErrorSchema(BaseModel):
    """The app's usual error shape, plus what the caller is the last owner of."""

    code: str
    message: str
    sole_owned_items: list[SoleOwnedItemSchema]


# Sample request body shown in Swagger (/docs): the seeded peter-parker's password.
DELETE_MY_ACCOUNT_EXAMPLES: Final[dict[str, Any]] = {
    "delete_my_account": {
        "summary": "Delete your own account",
        "value": {"password": "SpideySense2024!", "delete_sole_owned": False},
    },
}


def make_delete_my_account_router(*, cookie_name: str) -> APIRouter:
    router = make_error_aware_router(on_error=log_info)

    @router.post(
        "/delete/",
        error_map={
            AuthenticationError: status.HTTP_401_UNAUTHORIZED,
            AuthorizationError: status.HTTP_403_FORBIDDEN,
            # A password that breaks the password rules (RawPassword).
            BusinessTypeError: status.HTTP_400_BAD_REQUEST,
            # A wrong current password, as when changing it.
            ReAuthenticationError: status.HTTP_403_FORBIDDEN,
            StorageError: HTTP_503_SERVICE_UNAVAILABLE_RULE,
            PasswordHasherBusyError: HTTP_503_SERVICE_UNAVAILABLE_RULE,
        },
        status_code=status.HTTP_204_NO_CONTENT,
        response_class=Response,
        responses={status.HTTP_409_CONFLICT: {"model": SoleOwnedItemsErrorSchema}},
        dependencies=[Depends(APIKeyCookie(name=cookie_name))],
        description=getdoc(DeleteMyAccount),
    )
    @inject
    async def delete_my_account(
        request_schema: Annotated[DeleteMyAccountRequestSchema, Body(openapi_examples=DELETE_MY_ACCOUNT_EXAMPLES)],
        handler: FromDishka[DeleteMyAccount],
    ) -> Response:
        request = DeleteMyAccountRequest(
            password=request_schema.password,
            delete_sole_owned=request_schema.delete_sole_owned,
        )
        try:
            await handler.execute(request)
        except SoleOwnedItemsError as e:
            # Answered here, not through the error map: the body carries the list, so a frontend
            # can offer to hand each item over or tick the box (SEC.D5.US.J1.A3).
            body = SoleOwnedItemsErrorSchema(
                code="HTTP_409_CONFLICT",
                message=str(e),
                sole_owned_items=[SoleOwnedItemSchema(kind=item.kind, id=item.id, name=item.name) for item in e.items],
            )
            return JSONResponse(status_code=status.HTTP_409_CONFLICT, content=body.model_dump(mode="json"))
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    return router
