import os
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from uuid import UUID

import pytest
from elasticsearch import AsyncElasticsearch
from sqlalchemy import delete, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.base.core.common.entities.types_ import UserId, UserRole
from app.base.core.common.services.user import UserService
from app.base.core.common.value_objects.description import Description
from app.base.core.common.value_objects.search_query import SearchQuery
from app.base.core.common.value_objects.utc_datetime import UtcDatetime
from app.base.core.queries.query_support.offset_pagination import OffsetPaginationParams
from app.base.core.queries.query_support.sorting import SortingOrder, SortingParams
from app.base.main.config.loader import load_elasticsearch_settings
from app.base.outbound.exceptions import StorageError
from app.base.outbound.search_elasticsearch.client import make_elasticsearch_client
from app.base.outbound.search_elasticsearch.index import create_index
from app.modules.organizations.core.common.entities.organization import Organization, OrganizationId
from app.modules.organizations.core.common.entities.organization_membership import (
    OrganizationMembership,
    OrganizationRole,
)
from app.modules.organizations.core.common.factories.organization_membership_id_factory import (
    create_organization_membership_id,
)
from app.modules.organizations.core.common.value_objects.organization_name import OrganizationName
from app.modules.organizations.core.queries.ports.organization_reader import ListMyOrganizationsQm
from app.modules.organizations.core.queries.ports.organization_search import OrganizationSearch
from app.modules.organizations.outbound.adapters.elasticsearch_organization_search import (
    ElasticsearchOrganizationSearch,
)
from app.modules.organizations.outbound.adapters.elasticsearch_organization_search_index import (
    ElasticsearchOrganizationSearchIndex,
)
from app.modules.organizations.outbound.adapters.postgres_organization_search_index import (
    PostgresOrganizationSearchIndex,
)
from app.modules.organizations.outbound.adapters.sqla_organization_reader import SqlaOrganizationReader
from app.modules.organizations.outbound.adapters.sqla_organization_search import SqlaOrganizationSearch
from app.modules.organizations.outbound.persistence_sqla.mappings.organization import organizations_table
from app.modules.organizations.outbound.persistence_sqla.mappings.organization_membership import (
    organization_memberships_table,
)
from app.modules.organizations.outbound.search_elasticsearch.organizations_index import (
    ORGANIZATIONS_INDEX,
    index_all_organizations,
)
from tests.base.integration.with_infra.factories import create_user

# Organization search's adapters against the real stores (docs/plans/11-search.md, Steps 5 and 10).
# The same tests run against whichever backend SEARCH_BACKEND names: SqlaOrganizationSearch by
# default, ElasticsearchOrganizationSearch under `make test-docker search=elasticsearch`. A member's
# search narrows their own organizations list: only organizations where their membership is
# accepted, by the first letters of words in the name or the description, a name match first
# (Decision 8). Nobody else ever finds an organization, by name or description: not an outsider, not
# a pending or expired invitee, not a platform admin (SCH.D3.OM.J1.A2), on either backend, because
# membership is always checked in Postgres, at the moment of the search (Decision 10).

SEARCH_BACKEND = os.environ.get("SEARCH_BACKEND", "postgres")
elasticsearch_only = pytest.mark.skipif(
    SEARCH_BACKEND != "elasticsearch", reason="runs only under `make test-docker search=elasticsearch`"
)

FIRST_PAGE = OffsetPaginationParams(limit=20, offset=0)

# Fixed ids, in this order, so ties (ordered by id) can be asserted.
AVENGERS = OrganizationId(UUID("a0000000-0000-4000-8000-000000000001"))
DEFENDERS = OrganizationId(UUID("a0000000-0000-4000-8000-000000000003"))
DAILY_BUGLE = OrganizationId(UUID("a0000000-0000-4000-8000-000000000004"))
FAN_CLUB = OrganizationId(UUID("a0000000-0000-4000-8000-000000000005"))
WILD_HUNT = OrganizationId(UUID("a0000000-0000-4000-8000-000000000006"))

NOW = datetime.now(UTC)


class SearchUnderTest:
    """
    Hands a test the adapter for SEARCH_BACKEND once its scene is in Postgres. For Elasticsearch,
    every organization is first copied in from Postgres, as the rebuild command does
    (index_all_organizations), and the index refreshed, so the copies are searchable at once.
    """

    def __init__(self, session: AsyncSession, client: AsyncElasticsearch | None) -> None:
        self._session = session
        self._client = client

    async def adapter(self) -> OrganizationSearch:
        if self._client is None:
            return SqlaOrganizationSearch(self._session)
        await index_all_organizations(self._client, self._session)
        await self._client.indices.refresh(index=ORGANIZATIONS_INDEX.alias)
        return ElasticsearchOrganizationSearch(self._client, self._session)

    async def sync(self, organization_id: OrganizationId) -> None:
        """Brings one organization in step (Step 11), then makes the change searchable at once on
        Elasticsearch. On Postgres the adapter does nothing: its own index is kept with the row."""
        if self._client is None:
            await PostgresOrganizationSearchIndex().sync_organization(organization_id)
            return
        await ElasticsearchOrganizationSearchIndex(self._client, self._session).sync_organization(organization_id)
        await self._client.indices.refresh(index=ORGANIZATIONS_INDEX.alias)

    async def has_document(self, organization_id: OrganizationId) -> bool:
        """Whether Elasticsearch's index still holds a document for this organization."""
        assert self._client is not None
        return bool(await self._client.exists(index=ORGANIZATIONS_INDEX.alias, id=str(organization_id)))


@pytest.fixture
async def search(it_session: AsyncSession) -> AsyncIterator[SearchUnderTest]:
    if SEARCH_BACKEND != "elasticsearch":
        yield SearchUnderTest(it_session, None)
        return
    settings = load_elasticsearch_settings()
    client = make_elasticsearch_client(
        url=settings.URL,
        username=settings.USERNAME,
        password=settings.PASSWORD,
        request_timeout_s=settings.REQUEST_TIMEOUT_S,
    )
    try:
        # A fresh, empty index for every test, as it_db_clean empties the tables.
        await create_index(client, ORGANIZATIONS_INDEX)
        yield SearchUnderTest(it_session, client)
    finally:
        await client.close()


class People:
    """The ids of everyone in the scene, read out before the session expires its objects."""

    def __init__(self, **user_ids: UserId) -> None:
        self.peter = user_ids["peter"]
        self.wade = user_ids["wade"]
        self.bruce = user_ids["bruce"]
        self.diana = user_ids["diana"]
        self.miles = user_ids["miles"]


async def _add_scene(it_session: AsyncSession, it_user_service: UserService) -> People:
    users = {
        "peter": create_user(it_user_service, raw_username="peter-parker"),
        # In no organization at all: the outsider.
        "wade": create_user(it_user_service, raw_username="wade-wilson"),
        # Only a pending invitation to the Avengers.
        "bruce": create_user(it_user_service, raw_username="bruce-wayne"),
        # Only an expired invitation to the Avengers.
        "diana": create_user(it_user_service, raw_username="diana-prince"),
        # A platform admin in no organization: a platform role opens no organization.
        "miles": create_user(it_user_service, raw_username="miles-morales", role=UserRole.ADMIN),
    }
    it_session.add_all(users.values())
    await it_session.commit()
    people = People(**{name: user.id_ for name, user in users.items()})

    organizations = [
        (AVENGERS, "Avengers", "Earth's mightiest heroes."),
        (DEFENDERS, "Defenders", "Street-level heroes keeping Hell's Kitchen safe."),
        (DAILY_BUGLE, "Daily Bugle", "New York's finest tabloid newspaper."),
        # "avengers" three times in the description, never in the name: a name match must still
        # come first, though counting matches alone would favour it (Decision 8).
        (FAN_CLUB, "Fan Club", "Avengers fans: avengers, avengers and more avengers."),
        # An accented letter in the description: SearchQuery and the backend must agree that ë is a
        # letter (Decision 6).
        (WILD_HUNT, "Wild Hunt", "Led by Zoë."),
    ]
    for organization_id, name, description in organizations:
        it_session.add(
            Organization(
                id_=organization_id,
                name=OrganizationName(name),
                description=Description(description),
                created_by_user_id=people.peter,
                created_at=UtcDatetime(NOW),
            )
        )
    await it_session.commit()

    for organization_id, _name, _description in organizations:
        _add_membership(it_session, organization_id, people.peter, accepted=True)
    _add_membership(it_session, AVENGERS, people.bruce, accepted=False, expires_at=NOW + timedelta(days=7))
    _add_membership(it_session, AVENGERS, people.diana, accepted=False, expires_at=NOW - timedelta(days=3))
    await it_session.commit()
    return people


def _add_membership(
    it_session: AsyncSession,
    organization_id: OrganizationId,
    user_id: UserId,
    *,
    accepted: bool,
    expires_at: datetime | None = None,
) -> None:
    now = UtcDatetime(NOW)
    it_session.add(
        OrganizationMembership(
            id_=create_organization_membership_id(),
            organization_id=organization_id,
            user_id=user_id,
            role=OrganizationRole.MEMBER,
            invited_by_user_id=user_id,
            created_at=now,
            accepted_at=now if accepted else None,
            expires_at=None if accepted else UtcDatetime(expires_at or NOW),
        )
    )


def _ids(result: ListMyOrganizationsQm) -> list[UUID]:
    return [organization["id"] for organization in result["organizations"]]


@pytest.mark.story("SCH.D3.OM.J1.A1")
async def test_the_first_letters_of_a_name_find_it_with_the_lists_fields(
    it_session: AsyncSession, it_user_service: UserService, search: SearchUnderTest
) -> None:
    # A search never shows more, or different fields, than the list it narrows.
    people = await _add_scene(it_session, it_user_service)
    listed = await SqlaOrganizationReader(it_session).list_for_user(
        people.peter, pagination=FIRST_PAGE, sorting=SortingParams(field="name", order=SortingOrder.ASC)
    )
    avengers_in_list = next(o for o in listed["organizations"] if o["id"] == AVENGERS)
    sut = await search.adapter()

    result = await sut.search_for_user(people.peter, SearchQuery("ave"), pagination=FIRST_PAGE)

    # The Avengers' name matches, so it comes first; the Fan Club follows, matched by "avengers" in
    # its description.
    assert result["organizations"][0] == avengers_in_list
    assert _ids(result) == [AVENGERS, FAN_CLUB]


@pytest.mark.story("SCH.D3.OM.J1.A1")
async def test_every_word_matches_the_start_of_a_word(
    it_session: AsyncSession, it_user_service: UserService, search: SearchUnderTest
) -> None:
    people = await _add_scene(it_session, it_user_service)
    sut = await search.adapter()

    result = await sut.search_for_user(people.peter, SearchQuery("da bu"), pagination=FIRST_PAGE)

    assert _ids(result) == [DAILY_BUGLE]


@pytest.mark.story("SCH.D3.OM.J1.A1")
async def test_a_word_of_the_description_finds_it(
    it_session: AsyncSession, it_user_service: UserService, search: SearchUnderTest
) -> None:
    people = await _add_scene(it_session, it_user_service)
    sut = await search.adapter()

    result = await sut.search_for_user(people.peter, SearchQuery("heroes"), pagination=FIRST_PAGE)

    assert set(_ids(result)) == {AVENGERS, DEFENDERS}
    assert result["total"] == 2


@pytest.mark.story("SCH.D3.OM.J1.A1")
async def test_a_name_match_ranks_above_a_description_match(
    it_session: AsyncSession, it_user_service: UserService, search: SearchUnderTest
) -> None:
    people = await _add_scene(it_session, it_user_service)
    sut = await search.adapter()

    result = await sut.search_for_user(people.peter, SearchQuery("avengers"), pagination=FIRST_PAGE)

    assert _ids(result) == [AVENGERS, FAN_CLUB]


@pytest.mark.story("SCH.D3.OM.J1.A1")
async def test_an_accented_letter_is_a_letter_on_both_sides(
    it_session: AsyncSession, it_user_service: UserService, search: SearchUnderTest
) -> None:
    # SearchQuery keeps "zoë" whole (Python's isalnum), and the stored "Zoë" must be the same word
    # on the backend (Postgres's [:alnum:], Elasticsearch's \p{L}), or the search finds nothing
    # (Decision 6).
    people = await _add_scene(it_session, it_user_service)
    sut = await search.adapter()

    result = await sut.search_for_user(people.peter, SearchQuery("zoë"), pagination=FIRST_PAGE)

    assert _ids(result) == [WILD_HUNT]


@pytest.mark.story("SCH.D3.OM.J1.A1")
async def test_total_counts_every_match_on_every_page(
    it_session: AsyncSession, it_user_service: UserService, search: SearchUnderTest
) -> None:
    people = await _add_scene(it_session, it_user_service)
    sut = await search.adapter()

    first = await sut.search_for_user(
        people.peter, SearchQuery("heroes"), pagination=OffsetPaginationParams(limit=1, offset=0)
    )
    past_the_end = await sut.search_for_user(
        people.peter, SearchQuery("heroes"), pagination=OffsetPaginationParams(limit=1, offset=5)
    )

    assert len(first["organizations"]) == 1
    assert past_the_end["organizations"] == []
    assert (first["total"], past_the_end["total"]) == (2, 2)


@pytest.mark.story("SCH.D3.OM.J1.A2")
@pytest.mark.parametrize("text", ["avengers", "mightiest"])
@pytest.mark.parametrize("who", ["wade", "bruce", "diana", "miles"])
async def test_nobody_without_an_accepted_membership_finds_it_by_name_or_description(
    it_session: AsyncSession, it_user_service: UserService, search: SearchUnderTest, who: str, text: str
) -> None:
    # An outsider, a pending invitee, an expired invitee and a platform admin: an empty page, as if
    # the organization didn't exist (ORG.D1.US.J2.A1).
    people = await _add_scene(it_session, it_user_service)
    sut = await search.adapter()

    result = await sut.search_for_user(getattr(people, who), SearchQuery(text), pagination=FIRST_PAGE)

    assert result == {"organizations": [], "total": 0, "limit": 20, "offset": 0}


@pytest.mark.story("SCH.D3.OM.J1.A2")
async def test_a_member_whose_membership_is_gone_stops_finding_it_at_once(
    it_session: AsyncSession, it_user_service: UserService, search: SearchUnderTest
) -> None:
    # Leaving and being removed both delete the membership row. Both backends check memberships in
    # Postgres at the moment of the search, so nothing waits, not even for Elasticsearch's index.
    people = await _add_scene(it_session, it_user_service)
    sut = await search.adapter()
    assert _ids(await sut.search_for_user(people.peter, SearchQuery("def"), pagination=FIRST_PAGE)) == [DEFENDERS]

    await it_session.execute(
        delete(organization_memberships_table).where(
            organization_memberships_table.c.organization_id == DEFENDERS,
            organization_memberships_table.c.user_id == people.peter,
        )
    )
    await it_session.commit()

    assert _ids(await sut.search_for_user(people.peter, SearchQuery("def"), pagination=FIRST_PAGE)) == []


@pytest.mark.story("SCH.D4.SY.J1.A1")
async def test_a_renamed_organization_once_synced_is_found_by_its_new_name_only(
    it_session: AsyncSession, it_user_service: UserService, search: SearchUnderTest
) -> None:
    # Without the sync, Elasticsearch would still hold "Daily Bugle" (Step 11; Decision 18).
    people = await _add_scene(it_session, it_user_service)
    sut = await search.adapter()
    await it_session.execute(
        update(organizations_table).where(organizations_table.c.id == DAILY_BUGLE).values(name="Front Page")
    )
    await it_session.commit()

    await search.sync(DAILY_BUGLE)

    assert _ids(await sut.search_for_user(people.peter, SearchQuery("front"), pagination=FIRST_PAGE)) == [DAILY_BUGLE]
    assert _ids(await sut.search_for_user(people.peter, SearchQuery("bugle"), pagination=FIRST_PAGE)) == []


@pytest.mark.story("SCH.D4.SY.J1.A1")
@elasticsearch_only
async def test_a_deleted_organization_once_synced_leaves_no_document_in_the_index(
    it_session: AsyncSession, it_user_service: UserService, search: SearchUnderTest
) -> None:
    await _add_scene(it_session, it_user_service)
    await search.adapter()
    assert await search.has_document(DAILY_BUGLE)
    await it_session.execute(delete(organizations_table).where(organizations_table.c.id == DAILY_BUGLE))
    await it_session.commit()

    await search.sync(DAILY_BUGLE)

    assert not await search.has_document(DAILY_BUGLE)


@pytest.mark.story("SCH.D4.SY.J1.A1")
@elasticsearch_only
async def test_an_unreachable_elasticsearch_during_a_sync_is_a_storage_error(it_session: AsyncSession) -> None:
    # Raised, so the worker's task retries it with Celery on; with Celery off, the dispatcher logs
    # it instead of failing the saved change (docs/plans/11-search.md, Decision 21).
    client = make_elasticsearch_client(url="http://127.0.0.1:1", username="elastic", password="", request_timeout_s=1)
    try:
        with pytest.raises(StorageError):
            await ElasticsearchOrganizationSearchIndex(client, it_session).sync_organization(DAILY_BUGLE)
    finally:
        await client.close()


@elasticsearch_only
@pytest.mark.story("SCH.D3.OM.J1.A2")
async def test_an_organization_gone_from_postgres_but_still_in_the_index_is_never_shown(
    it_session: AsyncSession, it_user_service: UserService, search: SearchUnderTest
) -> None:
    # The index only says which ids match; who may see them, and the rows, come from Postgres
    # (Decision 10), so a document left behind shows nothing.
    people = await _add_scene(it_session, it_user_service)
    sut = await search.adapter()
    await it_session.execute(delete(organizations_table).where(organizations_table.c.id == DAILY_BUGLE))
    await it_session.commit()

    result = await sut.search_for_user(people.peter, SearchQuery("daily"), pagination=FIRST_PAGE)

    assert result == {"organizations": [], "total": 0, "limit": 20, "offset": 0}
