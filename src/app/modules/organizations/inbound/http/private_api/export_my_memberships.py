"""
GET /organizations/memberships/export/: the caller's memberships and invitations as a CSV download
(docs/plans/17-security.md, Step 5b-2; Decision 72; SEC.D5.US.J1.A1, POPIA s23).

Organizations' part of a user's data export: each unit offers its own export routes, and base
gathers nothing, so removing the module removes its export.
"""

from inspect import getdoc

from dishka import FromDishka
from dishka.integrations.fastapi import inject
from fastapi import APIRouter
from starlette import status
from starlette.responses import StreamingResponse

from app.base.core.common.authorization.exceptions import AuthorizationError
from app.base.core.common.csv_export import csv_text_chunks
from app.base.inbound.http.csv_download import csv_download_response
from app.base.inbound.http.errors.callbacks import log_info
from app.base.inbound.http.errors.router import make_error_aware_router
from app.base.inbound.http.errors.rules import HTTP_503_SERVICE_UNAVAILABLE_RULE
from app.base.outbound.auth_ctx.exceptions import AuthenticationError
from app.base.outbound.exceptions import ReaderError, StorageError
from app.modules.organizations.core.common.membership_export import EXPORT_FILENAME, MEMBERSHIP_EXPORT_HEADER
from app.modules.organizations.core.queries.export_my_memberships import ExportMyMemberships


def make_export_my_memberships_router() -> APIRouter:
    router = make_error_aware_router(on_error=log_info)

    @router.get(
        "/memberships/export/",
        error_map={
            # These two come from execute(), which checks the caller before the download starts,
            # so they still get their own status codes.
            AuthenticationError: status.HTTP_401_UNAUTHORIZED,
            AuthorizationError: status.HTTP_403_FORBIDDEN,
            # A database failure while checking the caller. One while the rows stream can't
            # change the status any more (the 200 has been sent): the download is cut short, and
            # the error is logged like any other unhandled one.
            StorageError: HTTP_503_SERVICE_UNAVAILABLE_RULE,
            ReaderError: HTTP_503_SERVICE_UNAVAILABLE_RULE,
        },
        status_code=status.HTTP_200_OK,
        # Swagger UI shows a CSV body instead of a JSON one.
        response_class=StreamingResponse,
        responses={status.HTTP_200_OK: {"content": {"text/csv": {}}, "description": "The CSV file."}},
        description=getdoc(ExportMyMemberships),
    )
    @inject
    async def export_my_memberships(
        interactor: FromDishka[ExportMyMemberships],
    ) -> StreamingResponse:
        # The rows are read page by page while the response is being sent. The request's DI
        # container (and its database session) stays open until the last byte has gone, because
        # dishka's middleware wraps the whole response.
        pages = await interactor.execute()
        return csv_download_response(
            filename=EXPORT_FILENAME,
            chunks=csv_text_chunks(MEMBERSHIP_EXPORT_HEADER, pages),
        )

    return router
