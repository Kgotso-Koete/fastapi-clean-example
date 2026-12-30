from dataclasses import dataclass
from uuid import UUID

from app.base.core.common.authorization.current_user_service import CurrentUserService
from app.base.core.common.file_exceptions import UserDocumentNotFoundError
from app.base.core.common.ports.file_storage import DownloadLink, FileContent, FileStorage
from app.base.core.common.value_objects.storage_key import StorageKey
from app.base.core.queries.ports.user_document_reader import UserDocumentReader


@dataclass(frozen=True, slots=True, kw_only=True)
class DownloadMyDocumentRequest:
    document_id: UUID


@dataclass(frozen=True, slots=True, kw_only=True)
class DownloadMyDocumentResponse:
    # The stored bytes, unchanged, with what the route needs to send them as a download (Decision
    # 14): the cleaned name a browser saves them as, and the type detected at upload. On S3 or R2, a
    # short-lived link to redirect to instead (Decision 16).
    file: FileContent | DownloadLink
    filename: str
    content_type: str


class DownloadMyDocument:
    """
    Sends one of the logged-in user's own documents (docs/plans/12-file-storage.md, Step 6;
    FIL.D3.US.J2.A3, FIL.D5.AT.J2.A1).

    The owner is checked every time the download is asked for (Decision 16): the document is
    looked up among the user's own only, so someone else's is "not found", the same as an id that
    never existed. Only then are its bytes fetched from storage.
    """

    def __init__(
        self,
        current_user_service: CurrentUserService,
        user_document_reader: UserDocumentReader,
        file_storage: FileStorage,
    ) -> None:
        self._current_user_service = current_user_service
        self._user_document_reader = user_document_reader
        self._file_storage = file_storage

    async def execute(self, request: DownloadMyDocumentRequest) -> DownloadMyDocumentResponse:
        user = await self._current_user_service.get_current_user()
        download = await self._user_document_reader.get_download_for_user(request.document_id, user.id_)
        if download is None:
            raise UserDocumentNotFoundError

        file = await self._file_storage.private_download(StorageKey(download["storage_key"]))
        return DownloadMyDocumentResponse(
            file=file,
            filename=download["filename"],
            content_type=download["content_type"],
        )
