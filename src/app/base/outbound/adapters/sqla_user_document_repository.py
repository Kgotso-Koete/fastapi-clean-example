from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.base.core.commands.ports.user_document_repository import UserDocumentRepository
from app.base.core.common.entities.types_ import UserId
from app.base.core.common.entities.user_document import UserDocument, UserDocumentId
from app.base.outbound.exceptions import StorageError
from app.base.outbound.persistence_sqla.mappings.user_document import user_documents_table


class SqlaUserDocumentRepository(UserDocumentRepository):
    """
    A user's private documents in Postgres, for the commands (docs/plans/12-file-storage.md,
    Step 6). Built like SqlaApiKeyRepository: ORM objects tracked by the session, saved on commit.
    """

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    def add(self, document: UserDocument) -> None:
        try:
            self._session.add(document)
        except SQLAlchemyError as e:
            raise StorageError from e

    async def count_for_user(self, user_id: UserId) -> int:
        stmt = select(func.count()).select_from(user_documents_table).where(user_documents_table.c.user_id == user_id)
        try:
            result = await self._session.execute(stmt)
        except SQLAlchemyError as e:
            raise StorageError from e
        return result.scalar_one()

    async def get_for_user(self, document_id: UserDocumentId, user_id: UserId) -> UserDocument | None:
        # Both the id and the owner in one WHERE: another user's document is simply not found
        # (FIL.D5.AT.J2.A1), never loaded and then checked.
        stmt = (
            select(UserDocument)
            .where(user_documents_table.c.id == document_id)
            .where(user_documents_table.c.user_id == user_id)
        )
        try:
            result = await self._session.execute(stmt)
        except SQLAlchemyError as e:
            raise StorageError from e
        return result.scalar_one_or_none()

    async def remove(self, document: UserDocument) -> None:
        try:
            await self._session.delete(document)
        except SQLAlchemyError as e:
            raise StorageError from e
