"""
A user's private documents (docs/plans/12-file-storage.md, Step 6; FIL.D3.US.J2.A1 to A4):

    GET    /api/v1/account/documents/                          ListMyDocuments
    POST   /api/v1/account/documents/                          UploadMyDocument
    GET    /api/v1/account/documents/{document_id}/download/   DownloadMyDocument
    DELETE /api/v1/account/documents/{document_id}/            DeleteMyDocument

Each answer is a document's fields plus its `download_url`, built here: where a file is stored is
never returned (Decision 9). An upload is a multipart form with one field, `file`; the type the
browser claims for it is ignored, and the app decides it from the bytes (Decision 14). The POST and
DELETE need the CSRF token like every write (FIL.D5.AT.J2.A2); the middleware checks it.
"""

from datetime import datetime
from inspect import getdoc
from typing import Annotated
from uuid import UUID

from dishka import FromDishka
from dishka.integrations.fastapi import inject
from fastapi import APIRouter, Depends, File, UploadFile, status
from fastapi.security import APIKeyCookie
from pydantic import BaseModel
from starlette.responses import Response

from app.base.core.commands.delete_my_document import DeleteMyDocument, DeleteMyDocumentRequest
from app.base.core.commands.upload_my_document import (
    UploadMyDocument,
    UploadMyDocumentRequest,
    UploadMyDocumentResponse,
)
from app.base.core.common.file_exceptions import FileCountLimitError, FileTooLargeError, UserDocumentNotFoundError
from app.base.core.common.ports.file_inspector import FileRefusedError
from app.base.core.queries.download_my_document import DownloadMyDocument, DownloadMyDocumentRequest
from app.base.core.queries.list_my_documents import ListMyDocuments
from app.base.core.queries.ports.user_document_reader import UserDocumentQm
from app.base.inbound.http.errors.callbacks import log_info
from app.base.inbound.http.errors.router import make_error_aware_router
from app.base.inbound.http.errors.rules import HTTP_503_SERVICE_UNAVAILABLE_RULE
from app.base.inbound.http.file_download import private_file_response
from app.base.outbound.auth_ctx.exceptions import AuthenticationError
from app.base.outbound.exceptions import ReaderError, StorageError

_DOCUMENTS_PATH = "/api/v1/account/documents/"


class MyDocumentSchema(BaseModel):
    """One of my documents, as every route here answers it."""

    id: UUID
    filename: str
    content_type: str
    size_bytes: int
    sha256: str
    width: int | None
    height: int | None
    created_at: datetime
    # Where to download it: the route below, which checks the owner every time (Decision 16).
    download_url: str


class MyDocumentsSchema(BaseModel):
    # Newest first. No paging: at most STORAGE_DOCUMENTS_MAX documents (Decision 6).
    documents: list[MyDocumentSchema]


def _schema(document: UserDocumentQm | UploadMyDocumentResponse) -> MyDocumentSchema:
    # The upload's answer and a list item carry the same fields, so both become the same schema.
    return MyDocumentSchema(**document, download_url=f"{_DOCUMENTS_PATH}{document['id']}/download/")


def make_my_documents_router(*, cookie_name: str, upload_max_body_bytes: int) -> APIRouter:
    router = make_error_aware_router(on_error=log_info)
    login_required = [Depends(APIKeyCookie(name=cookie_name))]

    @router.get(
        "/documents/",
        error_map={
            AuthenticationError: status.HTTP_401_UNAUTHORIZED,
            ReaderError: HTTP_503_SERVICE_UNAVAILABLE_RULE,
        },
        status_code=status.HTTP_200_OK,
        dependencies=login_required,
        description=getdoc(ListMyDocuments),
    )
    @inject
    async def list_my_documents(interactor: FromDishka[ListMyDocuments]) -> MyDocumentsSchema:
        result = await interactor.execute()
        return MyDocumentsSchema(documents=[_schema(document) for document in result["documents"]])

    @router.post(
        "/documents/",
        error_map={
            AuthenticationError: status.HTTP_401_UNAUTHORIZED,
            # Not a PDF, JPEG, PNG or WebP by its own bytes (FIL.D5.AT.J1.A1).
            FileRefusedError: status.HTTP_400_BAD_REQUEST,
            FileTooLargeError: status.HTTP_413_CONTENT_TOO_LARGE,
            # Already holding STORAGE_DOCUMENTS_MAX documents.
            FileCountLimitError: status.HTTP_409_CONFLICT,
            StorageError: HTTP_503_SERVICE_UNAVAILABLE_RULE,
        },
        status_code=status.HTTP_201_CREATED,
        dependencies=login_required,
        description=getdoc(UploadMyDocument),
        # Larger than every other route's (docs/plans/12-file-storage.md, Decisions 2, 28 and 29):
        # the largest document plus the form around it. FastAPI applies it to this route alone, and
        # cuts the body off as soon as more than this has been read (413).
        max_body_size=upload_max_body_bytes,
    )
    @inject
    async def upload_my_document(
        file: Annotated[UploadFile, File(description="A PDF, JPEG, PNG or WebP file.")],
        interactor: FromDishka[UploadMyDocument],
    ) -> MyDocumentSchema:
        # The name is the browser's, cleaned by the use case and used only to show and to name a
        # download; an upload without one is stored as "file" plus its type's extension.
        request = UploadMyDocumentRequest(filename=file.filename or "", content=await file.read())
        return _schema(await interactor.execute(request))

    @router.get(
        "/documents/{document_id}/download/",
        error_map={
            AuthenticationError: status.HTTP_401_UNAUTHORIZED,
            # Someone else's document too, so nobody learns it exists (FIL.D5.AT.J2.A1).
            UserDocumentNotFoundError: status.HTTP_404_NOT_FOUND,
            ReaderError: HTTP_503_SERVICE_UNAVAILABLE_RULE,
        },
        status_code=status.HTTP_200_OK,
        response_class=Response,
        dependencies=login_required,
        description=getdoc(DownloadMyDocument),
    )
    @inject
    async def download_my_document(document_id: UUID, interactor: FromDishka[DownloadMyDocument]) -> Response:
        result = await interactor.execute(DownloadMyDocumentRequest(document_id=document_id))
        # The bytes on disk, or a redirect to S3's or R2's short-lived link (Decision 16).
        return private_file_response(file=result.file, filename=result.filename, content_type=result.content_type)

    @router.delete(
        "/documents/{document_id}/",
        error_map={
            AuthenticationError: status.HTTP_401_UNAUTHORIZED,
            UserDocumentNotFoundError: status.HTTP_404_NOT_FOUND,
            StorageError: HTTP_503_SERVICE_UNAVAILABLE_RULE,
        },
        status_code=status.HTTP_204_NO_CONTENT,
        response_class=Response,
        dependencies=login_required,
        description=getdoc(DeleteMyDocument),
    )
    @inject
    async def delete_my_document(document_id: UUID, interactor: FromDishka[DeleteMyDocument]) -> Response:
        await interactor.execute(DeleteMyDocumentRequest(document_id=document_id))
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    return router
