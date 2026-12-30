from collections.abc import Sequence

from fastapi import APIRouter
from starlette.responses import RedirectResponse

from app.base.inbound.http.api_v1_router import make_v1_router
from app.base.inbound.http.health.router import make_health_router


def make_fastapi_root_router(
    *,
    debug_mode: bool,
    cookie_name: str,
    module_routers: Sequence[APIRouter],
    # The upload routes' body limits (docs/plans/12-file-storage.md, Decision 29).
    document_upload_max_body_bytes: int,
    image_upload_max_body_bytes: int,
) -> APIRouter:
    router = APIRouter()

    @router.get(
        "/",
        include_in_schema=False,
    )
    async def redirect_to_docs() -> RedirectResponse:
        return RedirectResponse(url="/docs")

    router.include_router(make_health_router(debug_mode=debug_mode))
    router.include_router(
        make_v1_router(
            cookie_name=cookie_name,
            module_routers=module_routers,
            document_upload_max_body_bytes=document_upload_max_body_bytes,
            image_upload_max_body_bytes=image_upload_max_body_bytes,
        )
    )

    # The debug error route that was here (/debug/test-error/) is deleted, as it asked to be once
    # alerting was tested (docs/plans/17-security.md, Step 3a; SEC.D3.AT.J1.A1): it let anyone cause
    # a 500 and an alert email, in production too. In development, /http_error/ in the health
    # router (APP_DEBUG_MODE=true only) still triggers a 500 to test alerting.

    return router
