"""
The account search index, as the handler that keeps it in step sees it (docs/plans/11-search.md,
Step 11; Decision 18; SCH.D4.SY.J1.A1).

One method, for every kind of change: bring this one account's entry in step with Postgres. The
adapter reads the account as it is now; there, it writes the entry, and gone, it drops it. So the
same call serves a sign-up, an edit and a deletion, and an event handled late or twice does no
harm (Decision 12).

On Postgres there is nothing to do: its search index is kept by Postgres itself, in the same
transaction as the row (Step 3). On Elasticsearch, the copy is written by this call.
"""

from abc import abstractmethod
from typing import Protocol

from app.base.core.common.entities.types_ import UserId


class AccountSearchIndex(Protocol):
    @abstractmethod
    async def sync_account(self, user_id: UserId) -> None: ...
