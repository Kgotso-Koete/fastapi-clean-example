from fastapi import APIRouter

from app.base.inbound.http.public_profiles.get_public_user_profile import make_get_public_user_profile_router


def make_public_profiles_router() -> APIRouter:
    """
    Base's public profile routes, under /api/v1/public-profiles in the web app
    (docs/plans/18-public-profiles.md, Step 13; Decision 1): routes anyone may call, with no cookie,
    so the router asks for none. Organizations' public profile shares the prefix and the tag, in its
    own router.
    """
    router = APIRouter(prefix="/public-profiles", tags=["Public profiles"])
    router.include_router(make_get_public_user_profile_router())
    return router
