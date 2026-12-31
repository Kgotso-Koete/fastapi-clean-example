from fastapi import APIRouter

from app.base.inbound.http.account.change_password import make_change_password_router
from app.base.inbound.http.account.delete_my_account import make_delete_my_account_router
from app.base.inbound.http.account.log_in import make_log_in_router
from app.base.inbound.http.account.log_out import make_log_out_router
from app.base.inbound.http.account.my_documents import make_my_documents_router
from app.base.inbound.http.account.my_images import make_my_images_router
from app.base.inbound.http.account.password_reset import make_password_reset_router
from app.base.inbound.http.account.profile import make_get_own_profile_router
from app.base.inbound.http.account.profile_visibility import make_profile_visibility_router
from app.base.inbound.http.account.sign_up import make_sign_up_router
from app.base.inbound.http.account.update_own_profile import make_update_own_profile_router


def make_account_router(
    *,
    cookie_name: str,
    document_upload_max_body_bytes: int,
    image_upload_max_body_bytes: int,
) -> APIRouter:
    router = APIRouter(prefix="/account", tags=["Account"])
    router.include_router(make_sign_up_router())
    router.include_router(make_log_in_router())
    router.include_router(make_change_password_router(cookie_name=cookie_name))
    router.include_router(make_log_out_router(cookie_name=cookie_name))
    router.include_router(make_get_own_profile_router(cookie_name=cookie_name))
    router.include_router(make_update_own_profile_router(cookie_name=cookie_name))
    # The password reset (docs/plans/17-security.md, Step 4b; SEC.D4.US.J1.A1).
    router.include_router(make_password_reset_router())
    # Deleting my account (docs/plans/17-security.md, Step 5d; SEC.D5.US.J1.A3).
    router.include_router(make_delete_my_account_router(cookie_name=cookie_name))
    # My private documents (docs/plans/12-file-storage.md, Step 6; FIL.D3.US.J2.A1 to A4).
    router.include_router(
        make_my_documents_router(cookie_name=cookie_name, upload_max_body_bytes=document_upload_max_body_bytes)
    )
    # My profile picture (docs/plans/12-file-storage.md, Step 7; FIL.D1.US.J1.A1, A3).
    router.include_router(
        make_my_images_router(cookie_name=cookie_name, upload_max_body_bytes=image_upload_max_body_bytes)
    )
    # Who may see my profile (docs/plans/18-public-profiles.md, Step 10; PUB.D2.US.J1.A1, A2).
    router.include_router(make_profile_visibility_router(cookie_name=cookie_name))
    return router
