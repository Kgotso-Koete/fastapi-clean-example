from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.base.core.common.value_objects.search_query import SearchQuery
from app.base.core.queries.models.user import UserQm
from app.base.core.queries.ports.user_reader import ListUsersQm
from app.base.core.queries.ports.user_search import UserSearch
from app.base.core.queries.query_support.offset_pagination import OffsetPaginationParams
from app.base.outbound.exceptions import ReaderError
from app.base.outbound.persistence_sqla.mappings.user import users_table
from app.base.outbound.persistence_sqla.mappings.user_search_index import USER_SEARCH_VECTOR
from app.base.outbound.persistence_sqla.text_search import SEARCH_CONFIG, prefix_tsquery_text


class SqlaUserSearch(UserSearch):
    """
    Account search on Postgres alone, with its built-in text search (docs/plans/11-search.md,
    Step 3; SCH.D2.AD.J1.A1). The default UserSearch: it needs no infrastructure beyond Postgres.

    Matches are ranked with ts_rank, so a username match comes before an email-only one, and equal
    matches are ordered by id, so pages never swap rows (Decision 8). The rows are the users list's
    rows exactly (same columns as SqlaUserReader), deactivated accounts included.
    """

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def search_users(self, query: SearchQuery, *, pagination: OffsetPaginationParams) -> ListUsersQm:
        tsquery = func.to_tsquery(SEARCH_CONFIG, prefix_tsquery_text(query))
        matches = USER_SEARCH_VECTOR.op("@@")(tsquery)
        stmt = (
            select(
                users_table.c.id,
                users_table.c.username,
                users_table.c.email,
                users_table.c.phone_number,
                users_table.c.role,
                users_table.c.is_active,
                users_table.c.created_at,
                users_table.c.updated_at,
                users_table.c.description,
                func.count().over().label("total"),
            )
            .where(matches)
            .order_by(func.ts_rank(USER_SEARCH_VECTOR, tsquery).desc(), users_table.c.id.asc())
            .limit(pagination.limit)
            .offset(pagination.offset)
        )
        try:
            rows = (await self._session.execute(stmt)).all()
        except SQLAlchemyError as e:
            raise ReaderError from e
        if not rows:
            # No row carries the window count, so count the matches on their own, as SqlaUserReader
            # does for an empty page: a page past the end still reports the true total.
            total_stmt = select(func.count()).select_from(users_table).where(matches)
            try:
                total = int(await self._session.scalar(total_stmt) or 0)
            except SQLAlchemyError as e:
                raise ReaderError from e
            return ListUsersQm(users=[], total=total, limit=pagination.limit, offset=pagination.offset)
        users = [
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
            for row in rows
        ]
        return ListUsersQm(users=users, total=rows[0].total, limit=pagination.limit, offset=pagination.offset)
