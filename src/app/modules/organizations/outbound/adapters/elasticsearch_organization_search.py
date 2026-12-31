import logging
from uuid import UUID

from elasticsearch import ApiError, AsyncElasticsearch, TransportError
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.base.core.common.entities.types_ import UserId
from app.base.core.common.value_objects.search_query import SearchQuery
from app.base.core.queries.query_support.offset_pagination import OffsetPaginationParams
from app.base.outbound.exceptions import ReaderError
from app.modules.organizations.core.queries.ports.organization_reader import ListMyOrganizationsQm, OrganizationQm
from app.modules.organizations.core.queries.ports.organization_search import OrganizationSearch
from app.modules.organizations.outbound.persistence_sqla.mappings.organization import organizations_table
from app.modules.organizations.outbound.persistence_sqla.mappings.organization_membership import (
    organization_memberships_table,
)
from app.modules.organizations.outbound.search_elasticsearch.organizations_index import ORGANIZATIONS_INDEX

logger = logging.getLogger(__name__)

_organizations = organizations_table
_memberships = organization_memberships_table

# Added to the score of every organization whose NAME holds every typed word, far above what the
# words' own matching can score, so a name match always comes before a description-only one
# (Decision 8), however often the description repeats the word.
_NAME_MATCH_BONUS = 1000


class ElasticsearchOrganizationSearch(OrganizationSearch):
    """
    Organization search on Elasticsearch (docs/plans/11-search.md, Step 10; SCH.D3.OM.J1.A1 and
    SCH.D3.OM.J1.A2), the optional OrganizationSearch when SEARCH_BACKEND=elasticsearch.

    Who may see an organization is decided in Postgres, at the moment of the search (Decision 10):
    first the caller's ACCEPTED memberships are read, then Elasticsearch is asked to search only
    those organizations. So an outsider, a pending or expired invitee and a platform admin in no
    organization find nothing, and a membership that is gone stops matching at once, whatever the
    index holds. The rows then come from Postgres, as list_for_user builds them. If Elasticsearch
    can't be reached or refuses the search, the error is logged and the search answers 503
    (Decision 15).
    """

    def __init__(self, client: AsyncElasticsearch, session: AsyncSession) -> None:
        self._client = client
        self._session = session

    async def search_for_user(
        self,
        user_id: UserId,
        query: SearchQuery,
        *,
        pagination: OffsetPaginationParams,
    ) -> ListMyOrganizationsQm:
        member_of = await self._accepted_organization_ids(user_id)
        if not member_of:
            return ListMyOrganizationsQm(organizations=[], total=0, limit=pagination.limit, offset=pagination.offset)
        words = " ".join(query.words)
        try:
            response = await self._client.search(
                index=ORGANIZATIONS_INDEX.alias,
                query={
                    "bool": {
                        # Only the caller's own organizations can be found at all.
                        "filter": [{"ids": {"values": [str(organization_id) for organization_id in member_of]}}],
                        # Every word must be in the name or the description, whichever it is.
                        "must": [
                            {
                                "multi_match": {
                                    "query": words,
                                    "type": "cross_fields",
                                    "operator": "and",
                                    "fields": ["name", "description"],
                                }
                            }
                        ],
                        # The name-match bonus (Decision 8).
                        "should": [
                            {
                                "constant_score": {
                                    "filter": {"match": {"name": {"query": words, "operator": "and"}}},
                                    "boost": _NAME_MATCH_BONUS,
                                }
                            }
                        ],
                    }
                },
                sort=[{"_score": "desc"}, {"id": "asc"}],
                from_=pagination.offset,
                size=pagination.limit,
                track_total_hits=True,
                source=False,
            )
        except (ApiError, TransportError) as e:
            logger.warning("Organization search: Elasticsearch failed: %s", e)
            raise ReaderError from e
        ids = [UUID(hit["_id"]) for hit in response["hits"]["hits"]]
        return ListMyOrganizationsQm(
            organizations=await self._rows_in_order(user_id, ids),
            total=response["hits"]["total"]["value"],
            limit=pagination.limit,
            offset=pagination.offset,
        )

    async def _accepted_organization_ids(self, user_id: UserId) -> list[UUID]:
        stmt = select(_memberships.c.organization_id).where(
            _memberships.c.user_id == user_id, _memberships.c.accepted_at.is_not(None)
        )
        try:
            return list((await self._session.scalars(stmt)).all())
        except SQLAlchemyError as e:
            raise ReaderError from e

    async def _rows_in_order(self, user_id: UserId, ids: list[UUID]) -> list[OrganizationQm]:
        """list_for_user's rows for `ids`, in the order given, leaving out any the caller no longer
        belongs to."""
        if not ids:
            return []
        counted = _memberships.alias("counted")
        member_count = (
            select(func.count())
            .select_from(counted)
            .where(counted.c.organization_id == _organizations.c.id)
            .where(counted.c.accepted_at.is_not(None))
            .scalar_subquery()
        )
        stmt = (
            select(
                _organizations.c.id,
                _organizations.c.name,
                _organizations.c.description,
                _organizations.c.created_at,
                _memberships.c.role,
                member_count.label("member_count"),
            )
            .select_from(_organizations.join(_memberships, _memberships.c.organization_id == _organizations.c.id))
            .where(
                _organizations.c.id.in_(ids),
                _memberships.c.user_id == user_id,
                _memberships.c.accepted_at.is_not(None),
            )
        )
        try:
            rows = {row.id: row for row in (await self._session.execute(stmt)).all()}
        except SQLAlchemyError as e:
            raise ReaderError from e
        return [
            OrganizationQm(
                id=row.id,
                name=row.name,
                description=row.description,
                role=row.role,
                member_count=row.member_count,
                created_at=row.created_at,
                # Filled by SearchMyOrganizations from images_for: the index never stores images
                # (docs/plans/12-file-storage.md, Decision 38).
                images=[],
            )
            for row in (rows.get(organization_id) for organization_id in ids)
            if row is not None
        ]
