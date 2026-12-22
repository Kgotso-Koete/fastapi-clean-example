from app.base.core.common.entities.types_ import UserId
from app.base.core.common.ports.account_search_index import AccountSearchIndex


class PostgresAccountSearchIndex(AccountSearchIndex):
    """
    Account search on Postgres needs no syncing (docs/plans/11-search.md, Step 11; Decision 18):
    its search index, ix_users_search, is kept by Postgres itself, in the same transaction as the
    row (Step 3). So the handler's call does nothing here, and search on Postgres is never stale.
    """

    async def sync_account(self, user_id: UserId) -> None:
        return None
