from inspect import getdoc
from typing import Annotated
from uuid import UUID

from dishka import FromDishka
from dishka.integrations.fastapi import inject
from fastapi import APIRouter, Path
from starlette import status

from app.base.core.common.public_profile_exceptions import PublicProfileNotFoundError
from app.base.inbound.http.errors.callbacks import log_info
from app.base.inbound.http.errors.router import make_error_aware_router
from app.base.inbound.http.errors.rules import HTTP_503_SERVICE_UNAVAILABLE_RULE
from app.base.outbound.exceptions import ReaderError
from app.modules.organizations.core.queries.get_public_organization_profile import (
    GetPublicOrganizationProfile,
    GetPublicOrganizationProfileRequest,
    PublicOrganizationProfileQm,
)


def make_get_public_organization_profile_router() -> APIRouter:
    # docs/plans/18-public-profiles.md, Step 7 (PUB.D1.VI.J1.A1): no cookie, API key or CSRF token
    # is asked for, so a visitor with no account can read it, and a logged-in caller gets the same.
    router = make_error_aware_router(on_error=log_info)

    @router.get(
        "/organizations/{organization_id}/",
        error_map={
            # Private or missing, alike (PUB.D3.AT.J1.A1).
            PublicProfileNotFoundError: status.HTTP_404_NOT_FOUND,
            ReaderError: HTTP_503_SERVICE_UNAVAILABLE_RULE,
        },
        status_code=status.HTTP_200_OK,
        description=getdoc(GetPublicOrganizationProfile),
    )
    @inject
    async def get_public_organization_profile(
        organization_id: Annotated[UUID, Path()],
        interactor: FromDishka[GetPublicOrganizationProfile],
    ) -> PublicOrganizationProfileQm:
        return await interactor.execute(GetPublicOrganizationProfileRequest(organization_id=organization_id))

    return router
