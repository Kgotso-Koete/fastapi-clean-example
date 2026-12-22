import logging
from uuid import UUID

from elasticsearch import ApiError, AsyncElasticsearch, TransportError
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.base.core.common.value_objects.search_query import SearchQuery
from app.base.core.queries.models.user import UserQm
from app.base.core.queries.ports.user_reader import ListUsersQm
from app.base.core.queries.ports.user_search import UserSearch
from app.base.core.queries.query_support.offset_pagination import OffsetPaginationParams
from app.base.outbound.exceptions import ReaderError
from app.base.outbound.persistence_sqla.mappings.user import users_table
from app.base.outbound.search_elasticsearch.accounts_index import ACCOUNTS_INDEX

logger = logging.getLogger(__name__)


class ElasticsearchUserSearch(UserSearch):
    """
    Account search on Elasticsearch (docs/plans/11-search.md, Step 10; SCH.D2.AD.J1.A1), the optional
    UserSearch when SEARCH_BACKEND=elasticsearch.

    Elasticsearch only says which account ids match, best first (Decision 10): every typed word must
    match the start of a word in the username or the email address, the username weighing double,
    then the score, then the id (Decisions 9 and 11). The rows themselves come from Postgres, with
    the users list's columns, so every field is as fresh as the list's, and an account gone from
    Postgres but still in the index shows nothing. If Elasticsearch can't be reached or refuses the
    search, the error is logged and the search answers 503 (Decision 15).
    """

    def __init__(self, client: AsyncElasticsearch, session: AsyncSession) -> None:
        self._client = client
        self._session = session

    async def search_users(self, query: SearchQuery, *, pagination: OffsetPaginationParams) -> ListUsersQm:
        try:
            response = await self._client.search(
                index=ACCOUNTS_INDEX.alias,
                query={
                    "multi_match": {
                        # The words only, never the raw text (SearchQuery, Decision 6).
                        "query": " ".join(query.words),
                        # Every word must be in one of the fields, whichever it is.
                        "type": "cross_fields",
                        "operator": "and",
                        "fields": ["username^2", "email"],
                    }
                },
                sort=[{"_score": "desc"}, {"id": "asc"}],
                from_=pagination.offset,
                size=pagination.limit,
                track_total_hits=True,
                source=False,
            )
        except (ApiError, TransportError) as e:
            # The error names the problem, never the password (it isn't part of the address).
            logger.warning("Account search: Elasticsearch failed: %s", e)
            raise ReaderError from e
        ids = [UUID(hit["_id"]) for hit in response["hits"]["hits"]]
        return ListUsersQm(
            users=await self._rows_in_order(ids),
            total=response["hits"]["total"]["value"],
            limit=pagination.limit,
            offset=pagination.offset,
        )

    async def _rows_in_order(self, ids: list[UUID]) -> list[UserQm]:
        """The users list's rows for `ids`, in the order given, leaving out any no longer in Postgres."""
        if not ids:
            return []
        stmt = select(
            users_table.c.id,
            users_table.c.username,
            users_table.c.email,
            users_table.c.phone_number,
            users_table.c.role,
            users_table.c.is_active,
            users_table.c.created_at,
            users_table.c.updated_at,
            users_table.c.description,
        ).where(users_table.c.id.in_(ids))
        try:
            rows = {row.id: row for row in (await self._session.execute(stmt)).all()}
        except SQLAlchemyError as e:
            raise ReaderError from e
        return [
            UserQm(
                id=row.id,
                username=row.username,
                email=row.email,
                phone_number=row.phone_number,
                role=row.role,
                is_active=row.is_active,
                created_at=row.created_at,
                updated_at=row.updated_at,
                description=row.description,
            )
            for row in (rows.get(user_id) for user_id in ids)
            if row is not None
        ]
