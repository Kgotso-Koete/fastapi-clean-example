from fastapi import APIRouter, Depends
from fastapi.security import APIKeyCookie

from app.modules.organizations.inbound.http.private_api.accept_organization_invitation import (
    make_accept_organization_invitation_router,
)
from app.modules.organizations.inbound.http.private_api.change_organization_member_role import (
    make_change_organization_member_role_router,
)
from app.modules.organizations.inbound.http.private_api.change_organization_visibility import (
    make_change_organization_visibility_router,
)
from app.modules.organizations.inbound.http.private_api.create_organization import make_create_organization_router
from app.modules.organizations.inbound.http.private_api.decline_organization_invitation import (
    make_decline_organization_invitation_router,
)
from app.modules.organizations.inbound.http.private_api.delete_organization import make_delete_organization_router
from app.modules.organizations.inbound.http.private_api.export_my_memberships import (
    make_export_my_memberships_router,
)
from app.modules.organizations.inbound.http.private_api.invite_organization_member import (
    make_invite_organization_member_router,
)
from app.modules.organizations.inbound.http.private_api.list_my_invitations import make_list_my_invitations_router
from app.modules.organizations.inbound.http.private_api.list_my_organizations import make_list_my_organizations_router
from app.modules.organizations.inbound.http.private_api.list_organization_members import (
    make_list_organization_members_router,
)
from app.modules.organizations.inbound.http.private_api.organization_documents import (
    make_organization_documents_router,
)
from app.modules.organizations.inbound.http.private_api.organization_images import make_organization_images_router
from app.modules.organizations.inbound.http.private_api.remove_organization_member import (
    make_remove_organization_member_router,
)
from app.modules.organizations.inbound.http.private_api.request_membership_export_email import (
    make_request_membership_export_email_router,
)
from app.modules.organizations.inbound.http.private_api.search_my_organizations import (
    make_search_my_organizations_router,
)
from app.modules.organizations.inbound.http.private_api.update_organization import make_update_organization_router


def make_organizations_router(
    *, cookie_name: str, document_upload_max_body_bytes: int, image_upload_max_body_bytes: int
) -> APIRouter:
    # Same shape as users/router.py: cookie-authenticated, one sub-router
    # per use case, grown one route at a time as each plan step lands.
    router = APIRouter(
        prefix="/organizations",
        tags=["Organizations"],
        dependencies=[Depends(APIKeyCookie(name=cookie_name))],
    )
    router.include_router(make_create_organization_router())
    router.include_router(make_invite_organization_member_router())
    router.include_router(make_accept_organization_invitation_router())
    router.include_router(make_decline_organization_invitation_router())
    router.include_router(make_remove_organization_member_router())
    router.include_router(make_change_organization_member_role_router())
    router.include_router(make_list_my_organizations_router())
    router.include_router(make_list_my_invitations_router())
    # /memberships/export/ can't be mistaken for an /{organization_id}/... route: no GET route
    # there has "export" as its second part (docs/plans/17-security.md, Step 5b-2).
    router.include_router(make_export_my_memberships_router())
    # The same export, emailed (Step 5b-5; Decision 75).
    router.include_router(make_request_membership_export_email_router())
    router.include_router(make_list_organization_members_router())
    router.include_router(make_delete_organization_router())
    router.include_router(make_update_organization_router())
    # Organization search (docs/plans/11-search.md, Step 6). A GET on /search/ fully matches this
    # route; the PATCH and DELETE routes on /{organization_id}/ match the path but not the method,
    # and Starlette serves a full match before them.
    router.include_router(make_search_my_organizations_router())
    # An organization's images (docs/plans/12-file-storage.md, Step 8); the upload route takes its
    # own, larger body limit (Decision 36).
    router.include_router(make_organization_images_router(upload_max_body_bytes=image_upload_max_body_bytes))
    # An organization's documents (Step 9), whose upload route takes the document limit.
    router.include_router(make_organization_documents_router(upload_max_body_bytes=document_upload_max_body_bytes))
    # Who may see the organization's public profile (docs/plans/18-public-profiles.md, Step 4).
    router.include_router(make_change_organization_visibility_router())
    return router
