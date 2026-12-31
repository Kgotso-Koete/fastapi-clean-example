"""
An organization's documents (docs/plans/12-file-storage.md, Step 9; FIL.D4.OM.J2.A1 to A3):

    GET    .../documents/                          ListOrganizationDocuments    (Member)
    POST   .../documents/                          UploadOrganizationDocument   (Admin)
    GET    .../documents/{document_id}/download/   DownloadOrganizationDocument (Member)
    DELETE .../documents/{document_id}/            DeleteOrganizationDocument   (Admin)

where ... is /organizations/{organization_id}.

Base's my_documents.py twin. Each answer is a document's fields, who uploaded it, and its
`download_url`, built here: where a file is stored is never returned (Decision 9). An upload is a
multipart form with one field, `file`; the type the browser claims is ignored, and the app decides
it from the bytes (Decision 14). The POST and DELETE need the CSRF token like every write
(FIL.D5.AT.J2.A2), and every route the session cookie, which the organizations router asks for.
"""

from datetime import datetime
from inspect import getdoc
from typing import Annotated, Any, Final
from uuid import UUID

from dishka import FromDishka
from dishka.integrations.fastapi import inject
from fastapi import APIRouter, File, Path, UploadFile
from pydantic import BaseModel
from starlette import status
from starlette.responses import Response

from app.base.core.common.authorization.exceptions import AuthorizationError
from app.base.core.common.file_exceptions import FileCountLimitError, FileTooLargeError
from app.base.core.common.ports.file_inspector import FileRefusedError
from app.base.inbound.http.errors.callbacks import log_info
from app.base.inbound.http.errors.router import make_error_aware_router
from app.base.inbound.http.errors.rules import HTTP_503_SERVICE_UNAVAILABLE_RULE
from app.base.inbound.http.file_download import private_file_response
from app.base.outbound.auth_ctx.exceptions import AuthenticationError
from app.base.outbound.exceptions import ReaderError, StorageError
from app.modules.organizations.core.commands.delete_organization_document import (
    DeleteOrganizationDocument,
    DeleteOrganizationDocumentRequest,
)
from app.modules.organizations.core.commands.upload_organization_document import (
    UploadOrganizationDocument,
    UploadOrganizationDocumentRequest,
    UploadOrganizationDocumentResponse,
)
from app.modules.organizations.core.common.authorization.organization_exceptions import OrganizationNotFoundError
from app.modules.organizations.core.common.organization_exceptions import OrganizationDocumentNotFoundError
from app.modules.organizations.core.queries.download_organization_document import (
    DownloadOrganizationDocument,
    DownloadOrganizationDocumentRequest,
)
from app.modules.organizations.core.queries.list_organization_documents import (
    ListOrganizationDocuments,
    ListOrganizationDocumentsRequest,
)
from app.modules.organizations.core.queries.ports.organization_document_reader import OrganizationDocumentQm

_ORGANIZATIONS_PATH: Final[str] = "/api/v1/organizations/"

# What every document route can answer besides its own refusals: not logged in, too low a role (a
# Member, on the writes), not a member at all (404, so the organization's existence isn't
# revealed), or the database or file storage failing.
_COMMON_ERRORS: Final[dict[type[Exception], Any]] = {
    AuthenticationError: status.HTTP_401_UNAUTHORIZED,
    AuthorizationError: status.HTTP_403_FORBIDDEN,
    OrganizationNotFoundError: status.HTTP_404_NOT_FOUND,
    StorageError: HTTP_503_SERVICE_UNAVAILABLE_RULE,
    ReaderError: HTTP_503_SERVICE_UNAVAILABLE_RULE,
}


class OrganizationDocumentSchema(BaseModel):
    """One of an organization's documents, as every route here answers it."""

    id: UUID
    filename: str
    content_type: str
    size_bytes: int
    sha256: str
    width: int | None
    height: int | None
    # Who uploaded it; null once that account is deleted (FIL.D6.SY.J1.A1).
    uploaded_by_user_id: UUID | None
    created_at: datetime
    # Where to download it: the route below, which checks the caller every time (Decision 16).
    download_url: str


class OrganizationDocumentsSchema(BaseModel):
    # Newest first. No paging: at most STORAGE_DOCUMENTS_MAX documents (Decision 6).
    documents: list[OrganizationDocumentSchema]


def _schema(
    organization_id: UUID, document: OrganizationDocumentQm | UploadOrganizationDocumentResponse
) -> OrganizationDocumentSchema:
    # The upload's answer and a list item carry the same fields, so both become the same schema.
    return OrganizationDocumentSchema(
        **document,
        download_url=f"{_ORGANIZATIONS_PATH}{organization_id}/documents/{document['id']}/download/",
    )


def make_organization_documents_router(*, upload_max_body_bytes: int) -> APIRouter:
    router = make_error_aware_router(on_error=log_info)

    @router.get(
        "/{organization_id}/documents/",
        error_map=_COMMON_ERRORS,
        status_code=status.HTTP_200_OK,
        description=getdoc(ListOrganizationDocuments),
    )
    @inject
    async def list_organization_documents(
        organization_id: Annotated[UUID, Path()],
        interactor: FromDishka[ListOrganizationDocuments],
    ) -> OrganizationDocumentsSchema:
        result = await interactor.execute(ListOrganizationDocumentsRequest(organization_id=organization_id))
        return OrganizationDocumentsSchema(
            documents=[_schema(organization_id, document) for document in result["documents"]]
        )

    @router.post(
        "/{organization_id}/documents/",
        error_map={
            **_COMMON_ERRORS,
            # Not a PDF, JPEG, PNG or WebP by its own bytes (FIL.D5.AT.J1.A1).
            FileRefusedError: status.HTTP_400_BAD_REQUEST,
            FileTooLargeError: status.HTTP_413_CONTENT_TOO_LARGE,
            # Already holding STORAGE_DOCUMENTS_MAX documents.
            FileCountLimitError: status.HTTP_409_CONFLICT,
        },
        status_code=status.HTTP_201_CREATED,
        description=getdoc(UploadOrganizationDocument),
        # The largest document plus the form around it (Decisions 2, 28 and 36), larger than every
        # other route's limit; FastAPI cuts the body off past it (413).
        max_body_size=upload_max_body_bytes,
    )
    @inject
    async def upload_organization_document(
        organization_id: Annotated[UUID, Path()],
        file: Annotated[UploadFile, File(description="A PDF, JPEG, PNG or WebP file.")],
        interactor: FromDishka[UploadOrganizationDocument],
    ) -> OrganizationDocumentSchema:
        request = UploadOrganizationDocumentRequest(
            organization_id=organization_id, filename=file.filename or "", content=await file.read()
        )
        return _schema(organization_id, await interactor.execute(request))

    @router.get(
        "/{organization_id}/documents/{document_id}/download/",
        error_map={
            **_COMMON_ERRORS,
            # Another organization's document too, so nobody learns it exists (FIL.D5.AT.J2.A1).
            OrganizationDocumentNotFoundError: status.HTTP_404_NOT_FOUND,
        },
        status_code=status.HTTP_200_OK,
        response_class=Response,
        description=getdoc(DownloadOrganizationDocument),
    )
    @inject
    async def download_organization_document(
        organization_id: Annotated[UUID, Path()],
        document_id: Annotated[UUID, Path()],
        interactor: FromDishka[DownloadOrganizationDocument],
    ) -> Response:
        result = await interactor.execute(
            DownloadOrganizationDocumentRequest(organization_id=organization_id, document_id=document_id)
        )
        # An attachment with nosniff on disk (Decision 14), or a redirect to S3's or R2's
        # short-lived link (Decision 16), by base's helper.
        return private_file_response(file=result.file, filename=result.filename, content_type=result.content_type)

    @router.delete(
        "/{organization_id}/documents/{document_id}/",
        error_map={
            **_COMMON_ERRORS,
            OrganizationDocumentNotFoundError: status.HTTP_404_NOT_FOUND,
        },
        status_code=status.HTTP_204_NO_CONTENT,
        response_class=Response,
        description=getdoc(DeleteOrganizationDocument),
    )
    @inject
    async def delete_organization_document(
        organization_id: Annotated[UUID, Path()],
        document_id: Annotated[UUID, Path()],
        interactor: FromDishka[DeleteOrganizationDocument],
    ) -> Response:
        await interactor.execute(
            DeleteOrganizationDocumentRequest(organization_id=organization_id, document_id=document_id)
        )
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    return router
