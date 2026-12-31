from fastapi import APIRouter

from app.modules.organizations.inbound.http.public_profiles.get_public_organization_profile import (
    make_get_public_organization_profile_router,
)


def make_public_profiles_router() -> APIRouter:
    """
    Organizations' public profile routes, under /api/v1/public-profiles in the web app
    (docs/plans/18-public-profiles.md, Step 7; Decision 1): the only organization routes that need
    no session cookie, so they sit in a router of their own, apart from private_api/'s, whose every
    route asks for the cookie. Base's public profile of a person shares the prefix and the tag.
    """
    router = APIRouter(prefix="/public-profiles", tags=["Public profiles"])
    router.include_router(make_get_public_organization_profile_router())
    return router
