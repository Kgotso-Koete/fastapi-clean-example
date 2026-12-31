from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.base.outbound.exceptions import StorageError
from app.modules.organizations.core.commands.ports.organization_document_repository import (
    OrganizationDocumentRepository,
)
from app.modules.organizations.core.common.entities.organization import OrganizationId
from app.modules.organizations.core.common.entities.organization_document import (
    OrganizationDocument,
    OrganizationDocumentId,
)
from app.modules.organizations.outbound.persistence_sqla.mappings.organization_document import (
    organization_documents_table,
)

_documents = organization_documents_table


class SqlaOrganizationDocumentRepository(OrganizationDocumentRepository):
    """
    An organization's documents in Postgres, for the commands (docs/plans/12-file-storage.md,
    Step 9): base's SqlaUserDocumentRepository twin. ORM objects tracked by the session, saved on
    commit.
    """

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    def add(self, document: OrganizationDocument) -> None:
        try:
            self._session.add(document)
        except SQLAlchemyError as e:
            raise StorageError from e

    async def count_for_organization(self, organization_id: OrganizationId) -> int:
        stmt = select(func.count()).select_from(_documents).where(_documents.c.organization_id == organization_id)
        try:
            result = await self._session.execute(stmt)
        except SQLAlchemyError as e:
            raise StorageError from e
        return result.scalar_one()

    async def get_for_organization(
        self, document_id: OrganizationDocumentId, organization_id: OrganizationId
    ) -> OrganizationDocument | None:
        # Both the id and the organization in one WHERE: another organization's document is simply
        # not found (FIL.D5.AT.J2.A1; Decision 1), never loaded and then checked.
        stmt = (
            select(OrganizationDocument)
            .where(_documents.c.id == document_id)
            .where(_documents.c.organization_id == organization_id)
        )
        try:
            result = await self._session.execute(stmt)
        except SQLAlchemyError as e:
            raise StorageError from e
        return result.scalar_one_or_none()

    async def remove(self, document: OrganizationDocument) -> None:
        try:
            await self._session.delete(document)
        except SQLAlchemyError as e:
            raise StorageError from e
