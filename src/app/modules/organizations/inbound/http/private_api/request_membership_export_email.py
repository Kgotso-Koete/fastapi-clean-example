"""
POST /organizations/memberships/export/email/: emails the caller their memberships export as a CSV
attachment (docs/plans/17-security.md, Step 5b-5; Decisions 72, 73, 75 and 76; SEC.D5.US.J1.A1).

A POST, not a GET option on the download (Decision 75): the CSRF check covers POST only, so a page
on another site can't make a logged-in browser send it, and browsers and proxies never prefetch or
retry a POST. It answers 202 Accepted at once: the file is built and sent in the background.
"""

from inspect import getdoc

from dishka import FromDishka
from dishka.integrations.fastapi import inject
from fastapi import APIRouter
from starlette import status
from starlette.responses import Response

from app.base.core.common.authorization.exceptions import AuthorizationError
from app.base.inbound.http.errors.callbacks import log_info
from app.base.inbound.http.errors.router import make_error_aware_router
from app.base.inbound.http.errors.rules import HTTP_503_SERVICE_UNAVAILABLE_RULE
from app.base.outbound.auth_ctx.exceptions import AuthenticationError
from app.base.outbound.exceptions import StorageError
from app.modules.organizations.core.commands.request_membership_export_email import RequestMembershipExportEmail


def make_request_membership_export_email_router() -> APIRouter:
    router = make_error_aware_router(on_error=log_info)

    @router.post(
        "/memberships/export/email/",
        error_map={
            AuthenticationError: status.HTTP_401_UNAUTHORIZED,
            # An unknown/inactive caller (CurrentUserService).
            AuthorizationError: status.HTTP_403_FORBIDDEN,
            # The outbox row couldn't be saved (Celery on), so nothing will be sent.
            StorageError: HTTP_503_SERVICE_UNAVAILABLE_RULE,
        },
        status_code=status.HTTP_202_ACCEPTED,
        # No body: 202 alone says "on its way". Swagger UI shows no response schema.
        response_class=Response,
        description=getdoc(RequestMembershipExportEmail),
    )
    @inject
    async def request_membership_export_email(
        interactor: FromDishka[RequestMembershipExportEmail],
    ) -> Response:
        await interactor.execute()
        return Response(status_code=status.HTTP_202_ACCEPTED)

    return router
