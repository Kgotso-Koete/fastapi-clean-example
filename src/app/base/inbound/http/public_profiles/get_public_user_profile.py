from inspect import getdoc

from dishka import FromDishka
from dishka.integrations.fastapi import inject
from fastapi import APIRouter, status

from app.base.core.common.public_profile_exceptions import PublicProfileNotFoundError
from app.base.core.queries.get_public_user_profile import GetPublicUserProfile, GetPublicUserProfileRequest
from app.base.core.queries.models.public_user_profile import PublicUserProfileQm
from app.base.inbound.http.errors.callbacks import log_info
from app.base.inbound.http.errors.router import make_error_aware_router
from app.base.inbound.http.errors.rules import HTTP_503_SERVICE_UNAVAILABLE_RULE
from app.base.outbound.exceptions import ReaderError


def make_get_public_user_profile_router() -> APIRouter:
    # docs/plans/18-public-profiles.md, Step 13 (PUB.D2.VI.J1.A1): no cookie, API key or CSRF token
    # is asked for, so a visitor with no account can read it, and a logged-in caller gets the same.
    router = make_error_aware_router(on_error=log_info)

    @router.get(
        "/users/{username}/",
        error_map={
            # Private, deactivated, missing, or a username nobody could have, alike (PUB.D3.AT.J1.A1).
            PublicProfileNotFoundError: status.HTTP_404_NOT_FOUND,
            ReaderError: HTTP_503_SERVICE_UNAVAILABLE_RULE,
        },
        status_code=status.HTTP_200_OK,
        description=getdoc(GetPublicUserProfile),
    )
    @inject
    async def get_public_user_profile(
        username: str,
        interactor: FromDishka[GetPublicUserProfile],
    ) -> PublicUserProfileQm:
        return await interactor.execute(GetPublicUserProfileRequest(username=username))

    return router
