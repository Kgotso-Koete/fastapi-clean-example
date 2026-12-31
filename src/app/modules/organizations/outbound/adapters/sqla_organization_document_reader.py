from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.base.outbound.exceptions import ReaderError
from app.modules.organizations.core.common.entities.organization import OrganizationId
from app.modules.organizations.core.queries.ports.organization_document_reader import (
    ListOrganizationDocumentsQm,
    OrganizationDocumentDownloadQm,
    OrganizationDocumentQm,
    OrganizationDocumentReader,
)
from app.modules.organizations.outbound.persistence_sqla.mappings.organization_document import (
    organization_documents_table,
)


class SqlaOrganizationDocumentReader(OrganizationDocumentReader):
    """
    An organization's documents in Postgres, for the queries (docs/plans/12-file-storage.md,
    Step 9): base's SqlaUserDocumentReader twin. Plain column reads, no ORM objects.
    """

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def list_by_organization(self, organization_id: OrganizationId) -> ListOrganizationDocumentsQm:
        c = organization_documents_table.c
        # Newest first; the id breaks a tie between two uploads in the same instant. No LIMIT: an
        # organization holds at most STORAGE_DOCUMENTS_MAX documents (Decision 6). Never the
        # storage key (Decision 9).
        stmt = (
            select(
                c.id,
                c.filename,
                c.content_type,
                c.size_bytes,
                c.sha256,
                c.width,
                c.height,
                c.uploaded_by_user_id,
                c.created_at,
            )
            .where(c.organization_id == organization_id)
            .order_by(c.created_at.desc(), c.id.desc())
        )
        try:
            rows = (await self._session.execute(stmt)).all()
        except SQLAlchemyError as e:
            raise ReaderError from e
        return ListOrganizationDocumentsQm(
            documents=[
                OrganizationDocumentQm(
                    id=row.id,
                    filename=row.filename,
                    content_type=row.content_type,
                    size_bytes=row.size_bytes,
                    sha256=row.sha256,
                    width=row.width,
                    height=row.height,
                    uploaded_by_user_id=row.uploaded_by_user_id,
                    created_at=row.created_at,
                )
                for row in rows
            ]
        )

    async def get_download_for_organization(
        self, document_id: UUID, organization_id: OrganizationId
    ) -> OrganizationDocumentDownloadQm | None:
        c = organization_documents_table.c
        # The organization is in the WHERE, so another organization's document comes back as None
        # (FIL.D5.AT.J2.A1; Decision 1).
        stmt = (
            select(c.storage_key, c.filename, c.content_type)
            .where(c.id == document_id)
            .where(c.organization_id == organization_id)
        )
        try:
            row = (await self._session.execute(stmt)).first()
        except SQLAlchemyError as e:
            raise ReaderError from e
        if row is None:
            return None
        return OrganizationDocumentDownloadQm(
            storage_key=row.storage_key, filename=row.filename, content_type=row.content_type
        )
