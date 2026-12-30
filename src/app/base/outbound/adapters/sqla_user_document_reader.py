from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.base.core.common.entities.types_ import UserId
from app.base.core.queries.ports.user_document_reader import (
    ListUserDocumentsQm,
    UserDocumentDownloadQm,
    UserDocumentQm,
    UserDocumentReader,
)
from app.base.outbound.exceptions import ReaderError
from app.base.outbound.persistence_sqla.mappings.user_document import user_documents_table


class SqlaUserDocumentReader(UserDocumentReader):
    """
    A user's private documents in Postgres, for the queries (docs/plans/12-file-storage.md,
    Step 6). Plain column reads, no ORM objects, as SqlaApiKeyReader does.
    """

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def list_by_user(self, user_id: UserId) -> ListUserDocumentsQm:
        c = user_documents_table.c
        # Newest first; the id breaks a tie between two uploads in the same instant. No LIMIT: a
        # user holds at most STORAGE_DOCUMENTS_MAX documents (Decision 6). Never the storage key
        # (Decision 9).
        stmt = (
            select(c.id, c.filename, c.content_type, c.size_bytes, c.sha256, c.width, c.height, c.created_at)
            .where(c.user_id == user_id)
            .order_by(c.created_at.desc(), c.id.desc())
        )
        try:
            result = await self._session.execute(stmt)
            rows = result.all()
        except SQLAlchemyError as e:
            raise ReaderError from e
        return ListUserDocumentsQm(
            documents=[
                UserDocumentQm(
                    id=row.id,
                    filename=row.filename,
                    content_type=row.content_type,
                    size_bytes=row.size_bytes,
                    sha256=row.sha256,
                    width=row.width,
                    height=row.height,
                    created_at=row.created_at,
                )
                for row in rows
            ]
        )

    async def get_download_for_user(self, document_id: UUID, user_id: UserId) -> UserDocumentDownloadQm | None:
        c = user_documents_table.c
        # The owner is in the WHERE, so another user's document comes back as None (FIL.D5.AT.J2.A1).
        stmt = select(c.storage_key, c.filename, c.content_type).where(c.id == document_id).where(c.user_id == user_id)
        try:
            result = await self._session.execute(stmt)
            row = result.first()
        except SQLAlchemyError as e:
            raise ReaderError from e
        if row is None:
            return None
        return UserDocumentDownloadQm(storage_key=row.storage_key, filename=row.filename, content_type=row.content_type)
