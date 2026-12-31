from inspect import getdoc
from typing import Annotated, Any, Final

from dishka import FromDishka
from dishka.integrations.fastapi import inject
from fastapi import APIRouter, Body, Depends, status
from fastapi.security import APIKeyCookie
from pydantic import BaseModel, ConfigDict

from app.base.core.commands.change_my_profile_visibility import (
    ChangeMyProfileVisibility,
    ChangeMyProfileVisibilityRequest,
    ChangeMyProfileVisibilityResponse,
)
from app.base.core.common.authorization.exceptions import AuthorizationError
from app.base.core.common.value_objects.visibility import Visibility
from app.base.inbound.http.errors.callbacks import log_info
from app.base.inbound.http.errors.router import make_error_aware_router
from app.base.inbound.http.errors.rules import HTTP_503_SERVICE_UNAVAILABLE_RULE
from app.base.outbound.auth_ctx.exceptions import AuthenticationError
from app.base.outbound.exceptions import StorageError


class ChangeMyProfileVisibilityBody(BaseModel):
    """The request body: the visibility my profile should have. Any other value is 422, from
    FastAPI, before the use case runs."""

    model_config = ConfigDict(frozen=True)

    visibility: Visibility


# Sample request bodies shown in Swagger (/docs), one per value.
CHANGE_MY_PROFILE_VISIBILITY_EXAMPLES: Final[dict[str, Any]] = {
    "public": {"summary": "Make my profile public", "value": {"visibility": "public"}},
    "private": {"summary": "Make my profile private again", "value": {"visibility": "private"}},
}


def make_profile_visibility_router(*, cookie_name: str) -> APIRouter:
    # docs/plans/18-public-profiles.md, Step 10 (PUB.D2.US.J1.A1, A2): a route of its own, not a
    # field on PATCH /profile/, because making something public is a deliberate act (Decision 5).
    # Same shape as profile.py: the account router has no cookie of its own (signing up and logging
    # in need none), so the route asks for it.
    router = make_error_aware_router(on_error=log_info)

    @router.put(
        "/profile/visibility/",
        error_map={
            AuthenticationError: status.HTTP_401_UNAUTHORIZED,
            StorageError: HTTP_503_SERVICE_UNAVAILABLE_RULE,
            # An inactive caller, as for every other change to one's own account.
            AuthorizationError: status.HTTP_403_FORBIDDEN,
        },
        status_code=status.HTTP_200_OK,
        dependencies=[Depends(APIKeyCookie(name=cookie_name))],
        description=getdoc(ChangeMyProfileVisibility),
    )
    @inject
    async def change_my_profile_visibility(
        body: Annotated[ChangeMyProfileVisibilityBody, Body(openapi_examples=CHANGE_MY_PROFILE_VISIBILITY_EXAMPLES)],
        interactor: FromDishka[ChangeMyProfileVisibility],
    ) -> ChangeMyProfileVisibilityResponse:
        return await interactor.execute(ChangeMyProfileVisibilityRequest(visibility=body.visibility))

    return router
