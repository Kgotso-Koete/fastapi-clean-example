"""
The accounts search index (docs/plans/11-search.md, Step 10; SCH.D2.AD.J1.A1).

Each document is what account search matches against, and nothing more: the account's id, username
and email address. Everything a search shows comes from Postgres (Decision 10), so no other personal
information is copied into the index.
"""

from typing import Any, Final

from elasticsearch import AsyncElasticsearch
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.base.outbound.persistence_sqla.mappings.user import users_table
from app.base.outbound.search_elasticsearch.index import IndexSpec

ACCOUNTS_INDEX: Final[IndexSpec] = IndexSpec(alias="search_accounts", searchable_fields=("username", "email"))

# What a document is made from: the rebuild reads every account with it, the sync just one (Step 11).
ACCOUNT_DOCUMENT_COLUMNS: Final = (users_table.c.id, users_table.c.username, users_table.c.email)


def account_document(row: Any) -> dict[str, str]:
    """One account's document, from a row read with ACCOUNT_DOCUMENT_COLUMNS."""
    return {"id": str(row.id), "username": row.username, "email": row.email}


async def index_all_accounts(
    client: AsyncElasticsearch, session: AsyncSession, index: str = ACCOUNTS_INDEX.alias
) -> int:
    """Writes every account in Postgres into `index` (the alias by default; a rebuild's new index by
    name, Step 12), in one bulk request, and returns how many it wrote."""
    rows = (await session.execute(select(*ACCOUNT_DOCUMENT_COLUMNS))).all()
    if not rows:
        return 0
    operations: list[dict[str, Any]] = []
    for row in rows:
        operations.append({"index": {"_index": index, "_id": str(row.id)}})
        operations.append(account_document(row))
    response = await client.bulk(operations=operations)
    if response["errors"]:
        msg = "Elasticsearch refused some account documents."
        raise RuntimeError(msg)
    return len(rows)
