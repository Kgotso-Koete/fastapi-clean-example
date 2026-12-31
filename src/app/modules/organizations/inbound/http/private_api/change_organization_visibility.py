from inspect import getdoc
from typing import Annotated, Any, Final
from uuid import UUID

from dishka import FromDishka
from dishka.integrations.fastapi import inject
from fastapi import APIRouter, Body, Path
from pydantic import BaseModel, ConfigDict
from starlette import status

from app.base.core.common.authorization.exceptions import AuthorizationError
from app.base.core.common.value_objects.visibility import Visibility
from app.base.inbound.http.errors.callbacks import log_info
from app.base.inbound.http.errors.router import make_error_aware_router
from app.base.inbound.http.errors.rules import HTTP_503_SERVICE_UNAVAILABLE_RULE
from app.base.outbound.auth_ctx.exceptions import AuthenticationError
from app.base.outbound.exceptions import ReaderError, StorageError
from app.modules.organizations.core.commands.change_organization_visibility import (
    ChangeOrganizationVisibility,
    ChangeOrganizationVisibilityRequest,
    ChangeOrganizationVisibilityResponse,
)
from app.modules.organizations.core.common.authorization.organization_exceptions import OrganizationNotFoundError


class ChangeOrganizationVisibilityBody(BaseModel):
    """The request body: the visibility the organization's profile should have. Any other value is
    422, from FastAPI, before the use case runs."""

    model_config = ConfigDict(frozen=True)

    visibility: Visibility


# Sample request bodies shown in Swagger (/docs), one per value.
CHANGE_ORGANIZATION_VISIBILITY_EXAMPLES: Final[dict[str, Any]] = {
    "public": {"summary": "Make the profile public", "value": {"visibility": "public"}},
    "private": {"summary": "Make the profile private again", "value": {"visibility": "private"}},
}


def make_change_organization_visibility_router() -> APIRouter:
    # docs/plans/18-public-profiles.md, Step 4 (PUB.D1.OM.J1.A1, A2): a route of its own, not a
    # field on PATCH /{organization_id}/, because making something public is a deliberate act
    # (Decision 5). Same shape as update_organization.py.
    router = make_error_aware_router(on_error=log_info)

    @router.put(
        "/{organization_id}/visibility/",
        error_map={
            AuthenticationError: status.HTTP_401_UNAUTHORIZED,
            StorageError: HTTP_503_SERVICE_UNAVAILABLE_RULE,
            # MembershipChecker's lookup failing.
            ReaderError: HTTP_503_SERVICE_UNAVAILABLE_RULE,
            # A member below ADMIN (PUB.D3.AT.J1.A3).
            AuthorizationError: status.HTTP_403_FORBIDDEN,
            # Not a member at all, or the organization is gone: its existence isn't revealed.
            OrganizationNotFoundError: status.HTTP_404_NOT_FOUND,
        },
        status_code=status.HTTP_200_OK,
        description=getdoc(ChangeOrganizationVisibility),
    )
    @inject
    async def change_organization_visibility(
        organization_id: Annotated[UUID, Path()],
        body: Annotated[
            ChangeOrganizationVisibilityBody,
            Body(openapi_examples=CHANGE_ORGANIZATION_VISIBILITY_EXAMPLES),
        ],
        interactor: FromDishka[ChangeOrganizationVisibility],
    ) -> ChangeOrganizationVisibilityResponse:
        request = ChangeOrganizationVisibilityRequest(organization_id=organization_id, visibility=body.visibility)
        return await interactor.execute(request)

    return router
