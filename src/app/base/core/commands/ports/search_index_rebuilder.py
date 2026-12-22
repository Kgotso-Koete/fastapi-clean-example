"""
How `search reindex` rebuilds one search index (docs/plans/11-search.md, Step 12; Decision 20;
SCH.D4.OP.J1.A2).

The command is base's, but each index belongs to the unit whose data it copies: accounts to base,
organizations to Organizations. base may not import a module, so base owns this contract and each
unit implements it, the same pattern as AccountDeletionParticipant. Each unit lists its rebuilders
in its main/module.py (SEARCH_INDEX_REBUILDERS), and base's main/ collects them, base's own first.
"""

from abc import abstractmethod
from dataclasses import dataclass
from typing import NewType, Protocol


@dataclass(frozen=True, slots=True, kw_only=True)
class RebuiltIndex:
    """What one rebuild did: which index (its alias, the name searches use), and how many documents
    it now holds, so the operator can compare them with Postgres."""

    index: str
    documents: int


class SearchIndexRebuilder(Protocol):
    @abstractmethod
    async def rebuild(self) -> RebuiltIndex:
        """Rebuild this index from Postgres, without ever leaving searches without an index."""
        ...


# Every index to rebuild, base's first, then each registered unit's in registration order, built by
# base's main/. Empty when there's nothing to rebuild (SEARCH_BACKEND=postgres keeps its own).
SearchIndexRebuilders = NewType("SearchIndexRebuilders", tuple[SearchIndexRebuilder, ...])
