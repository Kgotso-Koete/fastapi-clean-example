import hashlib
from datetime import UTC, datetime

import pytest
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from app.base.core.common.entities.types_ import UserId
from app.base.core.common.services.user import UserService
from app.base.core.common.value_objects.description import Description
from app.base.core.common.value_objects.storage_key import StorageKey, StorageVisibility
from app.base.core.common.value_objects.stored_file import StoredFile
from app.base.core.common.value_objects.stored_file_name import StoredFileName
from app.base.core.common.value_objects.utc_datetime import UtcDatetime
from app.base.outbound.persistence_sqla.mappings.user import users_table
from app.modules.organizations.core.common.entities.organization import Organization, OrganizationId
from app.modules.organizations.core.common.entities.organization_document import OrganizationDocument
from app.modules.organizations.core.common.factories.organization_document_id_factory import (
    create_organization_document_id,
)
from app.modules.organizations.core.common.factories.organization_id_factory import create_organization_id
from app.modules.organizations.core.common.value_objects.organization_name import OrganizationName
from app.modules.organizations.outbound.adapters.sqla_organization_document_reader import (
    SqlaOrganizationDocumentReader,
)
from app.modules.organizations.outbound.adapters.sqla_organization_document_repository import (
    SqlaOrganizationDocumentRepository,
)
from app.modules.organizations.outbound.persistence_sqla.mappings.organization import organizations_table
from tests.base.integration.with_infra.factories import create_user

# An organization's documents in the real Postgres table (docs/plans/12-file-storage.md, Step 9):
# base's user_documents twin, plus who uploaded each. The repository the commands use and the reader
# the queries use, each built directly on it_session. Every lookup includes the organization, so
# another organization's document never comes back (FIL.D5.AT.J2.A1; Decision 1). Each test carries
# the story whose criterion it most directly protects (AGENTS.md Clause 8.5).

_EARLIER = datetime(2026, 12, 26, 9, 0, tzinfo=UTC)
_LATER = datetime(2026, 12, 26, 10, 0, tzinfo=UTC)


async def _persist_user(it_session: AsyncSession, it_user_service: UserService) -> UserId:
    # A real users row, for the organization's creator and the document's uploader.
    user = create_user(it_user_service)
    it_session.add(user)
    await it_session.commit()
    return user.id_


async def _persist_organization(it_session: AsyncSession, creator: UserId, name: str) -> OrganizationId:
    organization = Organization(
        id_=create_organization_id(),
        name=OrganizationName(name),
        description=Description(f"The {name}."),
        created_by_user_id=creator,
        created_at=UtcDatetime(_EARLIER),
    )
    it_session.add(organization)
    await it_session.commit()
    return organization.id_


def _document(
    organization_id: OrganizationId,
    uploaded_by: UserId,
    *,
    uploaded_at: datetime,
    content: bytes = b"%PDF-1.7\n the charter",
) -> OrganizationDocument:
    return OrganizationDocument(
        id_=create_organization_document_id(),
        organization_id=organization_id,
        uploaded_by_user_id=uploaded_by,
        stored_file=StoredFile(
            storage_key=StorageKey.new(StorageVisibility.PRIVATE, f"organizations/{organization_id}/documents", ".pdf"),
            filename=StoredFileName("charter.pdf"),
            content_type="application/pdf",
            size_bytes=len(content),
            sha256=hashlib.sha256(content).hexdigest(),
        ),
        created_at=UtcDatetime(uploaded_at),
    )


async def _saved(it_session: AsyncSession, *documents: OrganizationDocument) -> None:
    repository = SqlaOrganizationDocumentRepository(it_session)
    for document in documents:
        repository.add(document)
    await it_session.commit()


@pytest.mark.story("FIL.D4.OM.J2.A1")
async def test_a_saved_document_comes_back_whole_for_its_organization_and_is_counted(
    it_session: AsyncSession,
    it_user_service: UserService,
) -> None:
    natasha = await _persist_user(it_session, it_user_service)
    avengers = await _persist_organization(it_session, natasha, "Avengers")
    x_men = await _persist_organization(it_session, natasha, "X-Men")
    document = _document(avengers, natasha, uploaded_at=_EARLIER)
    await _saved(it_session, document)
    it_session.expunge_all()  # read it back from the table, not from the session's memory
    repository = SqlaOrganizationDocumentRepository(it_session)

    found = await repository.get_for_organization(document.id_, avengers)

    assert found is not None
    assert found.stored_file == document.stored_file
    assert (found.uploaded_by_user_id, found.created_at) == (natasha, document.created_at)
    assert await repository.count_for_organization(avengers) == 1
    assert await repository.count_for_organization(x_men) == 0


@pytest.mark.story("FIL.D5.AT.J2.A1")
async def test_another_organizations_document_is_never_found(
    it_session: AsyncSession,
    it_user_service: UserService,
) -> None:
    # Decision 1: an X-Men document asked for under the Avengers, by someone in both.
    owner = await _persist_user(it_session, it_user_service)
    avengers = await _persist_organization(it_session, owner, "Avengers")
    x_men = await _persist_organization(it_session, owner, "X-Men")
    x_men_document = _document(x_men, owner, uploaded_at=_EARLIER)
    await _saved(it_session, x_men_document)

    repository = SqlaOrganizationDocumentRepository(it_session)
    reader = SqlaOrganizationDocumentReader(it_session)
    assert await repository.get_for_organization(x_men_document.id_, avengers) is None
    assert await reader.get_download_for_organization(x_men_document.id_, avengers) is None


@pytest.mark.story("FIL.D4.OM.J2.A3")
async def test_a_removed_document_is_gone(
    it_session: AsyncSession,
    it_user_service: UserService,
) -> None:
    owner = await _persist_user(it_session, it_user_service)
    avengers = await _persist_organization(it_session, owner, "Avengers")
    document = _document(avengers, owner, uploaded_at=_EARLIER)
    await _saved(it_session, document)
    repository = SqlaOrganizationDocumentRepository(it_session)

    await repository.remove(document)
    await it_session.commit()

    assert await repository.get_for_organization(document.id_, avengers) is None
    assert await repository.count_for_organization(avengers) == 0


@pytest.mark.story("FIL.D4.OM.J2.A2")
async def test_the_list_holds_only_the_organizations_documents_newest_first(
    it_session: AsyncSession,
    it_user_service: UserService,
) -> None:
    natasha = await _persist_user(it_session, it_user_service)
    avengers = await _persist_organization(it_session, natasha, "Avengers")
    x_men = await _persist_organization(it_session, natasha, "X-Men")
    older = _document(avengers, natasha, uploaded_at=_EARLIER)
    newer = _document(avengers, natasha, uploaded_at=_LATER, content=b"%PDF-1.7\n the newer charter")
    another_organizations = _document(x_men, natasha, uploaded_at=_LATER)
    await _saved(it_session, older, newer, another_organizations)

    result = await SqlaOrganizationDocumentReader(it_session).list_by_organization(avengers)

    assert [d["id"] for d in result["documents"]] == [newer.id_, older.id_]
    # The whole row, never the storage key (Decision 9).
    assert result["documents"][0] == {
        "id": newer.id_,
        "filename": "charter.pdf",
        "content_type": "application/pdf",
        "size_bytes": newer.stored_file.size_bytes,
        "sha256": newer.stored_file.sha256,
        "width": None,
        "height": None,
        "uploaded_by_user_id": natasha,
        "created_at": _LATER,
    }


@pytest.mark.story("FIL.D4.OM.J2.A2")
async def test_the_download_details_name_where_the_organizations_file_is(
    it_session: AsyncSession,
    it_user_service: UserService,
) -> None:
    owner = await _persist_user(it_session, it_user_service)
    avengers = await _persist_organization(it_session, owner, "Avengers")
    document = _document(avengers, owner, uploaded_at=_EARLIER)
    await _saved(it_session, document)

    download = await SqlaOrganizationDocumentReader(it_session).get_download_for_organization(document.id_, avengers)

    assert download == {
        "storage_key": document.stored_file.storage_key.value,
        "filename": "charter.pdf",
        "content_type": "application/pdf",
    }


@pytest.mark.story("FIL.D6.SY.J1.A2")
async def test_a_deleted_organizations_documents_go_with_it(
    it_session: AsyncSession,
    it_user_service: UserService,
) -> None:
    # The rows leave with their organization by ON DELETE CASCADE (Decision 18); the files
    # themselves are deleted by Step 10's handler.
    owner = await _persist_user(it_session, it_user_service)
    avengers = await _persist_organization(it_session, owner, "Avengers")
    await _saved(it_session, _document(avengers, owner, uploaded_at=_EARLIER))
    it_session.expunge_all()

    await it_session.execute(delete(organizations_table).where(organizations_table.c.id == avengers))
    await it_session.commit()

    assert await SqlaOrganizationDocumentRepository(it_session).count_for_organization(avengers) == 0


@pytest.mark.story("FIL.D6.SY.J1.A1")
async def test_a_deleted_uploaders_documents_stay_with_their_organization(
    it_session: AsyncSession,
    it_user_service: UserService,
) -> None:
    # ON DELETE SET NULL (Decision 18), like organizations.created_by_user_id: the document is the
    # organization's, so it stays, and the list shows nobody as its uploader.
    owner = await _persist_user(it_session, it_user_service)
    uploader = await _persist_user(it_session, it_user_service)
    avengers = await _persist_organization(it_session, owner, "Avengers")
    document = _document(avengers, uploader, uploaded_at=_EARLIER)
    await _saved(it_session, document)
    it_session.expunge_all()

    await it_session.execute(delete(users_table).where(users_table.c.id == uploader))
    await it_session.commit()

    result = await SqlaOrganizationDocumentReader(it_session).list_by_organization(avengers)
    assert [(d["id"], d["uploaded_by_user_id"]) for d in result["documents"]] == [(document.id_, None)]
