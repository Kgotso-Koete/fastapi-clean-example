"""
The organizations search index (docs/plans/11-search.md, Step 10; SCH.D3.OM.J1.A1).

Each document is what organization search matches against: the organization's id, name and
description, analysed the way base's search_elasticsearch/index.py describes. Who may see an
organization is never stored here: membership is checked in Postgres at every search (Decision 10).
"""

from typing import Any, Final

from elasticsearch import AsyncElasticsearch
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.base.outbound.search_elasticsearch.index import IndexSpec
from app.modules.organizations.outbound.persistence_sqla.mappings.organization import organizations_table

ORGANIZATIONS_INDEX: Final[IndexSpec] = IndexSpec(
    alias="search_organizations", searchable_fields=("name", "description")
)

# What a document is made from: the rebuild reads every organization with it, the sync just one
# (Step 11).
ORGANIZATION_DOCUMENT_COLUMNS: Final = (
    organizations_table.c.id,
    organizations_table.c.name,
    organizations_table.c.description,
)


def organization_document(row: Any) -> dict[str, str]:
    """One organization's document, from a row read with ORGANIZATION_DOCUMENT_COLUMNS."""
    return {"id": str(row.id), "name": row.name, "description": row.description}


async def index_all_organizations(
    client: AsyncElasticsearch, session: AsyncSession, index: str = ORGANIZATIONS_INDEX.alias
) -> int:
    """Writes every organization in Postgres into `index` (the alias by default; a rebuild's new
    index by name, Step 12), in one bulk request, and returns how many it wrote."""
    rows = (await session.execute(select(*ORGANIZATION_DOCUMENT_COLUMNS))).all()
    if not rows:
        return 0
    operations: list[dict[str, Any]] = []
    for row in rows:
        operations.append({"index": {"_index": index, "_id": str(row.id)}})
        operations.append(organization_document(row))
    response = await client.bulk(operations=operations)
    if response["errors"]:
        msg = "Elasticsearch refused some organization documents."
        raise RuntimeError(msg)
    return len(rows)
