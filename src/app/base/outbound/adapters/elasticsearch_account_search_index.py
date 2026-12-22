import logging

from elasticsearch import ApiError, AsyncElasticsearch, NotFoundError, TransportError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.base.core.common.entities.types_ import UserId
from app.base.core.common.ports.account_search_index import AccountSearchIndex
from app.base.outbound.exceptions import StorageError
from app.base.outbound.persistence_sqla.mappings.user import users_table
from app.base.outbound.search_elasticsearch.accounts_index import (
    ACCOUNT_DOCUMENT_COLUMNS,
    ACCOUNTS_INDEX,
    account_document,
)

logger = logging.getLogger(__name__)


class ElasticsearchAccountSearchIndex(AccountSearchIndex):
    """
    Brings one account's document in step with Postgres (docs/plans/11-search.md, Step 11;
    Decisions 12 and 18; SCH.D4.SY.J1.A1). It reads the account as it is now: there, its document
    is written (created or replaced); gone, its document is deleted. So a sign-up, an edit and a
    deletion are the same call, and a late or repeated event does no harm.
    """

    def __init__(self, client: AsyncElasticsearch, session: AsyncSession) -> None:
        self._client = client
        self._session = session

    async def sync_account(self, user_id: UserId) -> None:
        row = (
            await self._session.execute(select(*ACCOUNT_DOCUMENT_COLUMNS).where(users_table.c.id == user_id))
        ).one_or_none()
        try:
            if row is not None:
                await self._client.index(index=ACCOUNTS_INDEX.alias, id=str(user_id), document=account_document(row))
            else:
                await self._delete(user_id)
        except (ApiError, TransportError) as e:
            # Raised (Decision 21): with Celery on, the worker's task retries it (3 times, 10 seconds
            # apart), so a short outage heals itself; with Celery off, the dispatcher logs it rather
            # than failing the saved change. Search never shows wrong rows meanwhile (Decision 10),
            # and `search reindex` repairs anything a longer outage leaves behind (Step 12).
            logger.warning("Account search index: could not sync account %s: %s", user_id, e)
            raise StorageError from e

    async def _delete(self, user_id: UserId) -> None:
        try:
            await self._client.delete(index=ACCOUNTS_INDEX.alias, id=str(user_id))
        except NotFoundError:
            # Never indexed, or already deleted by an earlier event: nothing to do.
            return
