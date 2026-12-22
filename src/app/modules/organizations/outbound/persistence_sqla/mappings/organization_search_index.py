"""
What organization search matches against, and the index that makes it fast (docs/plans/11-search.md,
Decisions 5 to 8; SCH.D3.OM.J1.A1).

An organization's searchable words are its name's (weight A) and its description's (weight B);
base's text_search.py says how a column becomes words. SqlaOrganizationSearch also uses the
name's words alone, to put a name match first: ts_rank counts how often words match, so a
description that repeats a word could otherwise outrank a name (Decision 8).

The expressions are written once, here, and used by both the index and the adapter: Postgres uses an
expression index only for a query that repeats the same expression (Decision 7). Listed in the
module's TABLE_MAPPINGS, after the organizations table, so Alembic sees the index and `make
migration` generates it (AGENTS.md Clause 7.7).
"""

from sqlalchemy import ColumnElement, Index

from app.base.outbound.persistence_sqla.text_search import weighted_words
from app.modules.organizations.outbound.persistence_sqla.mappings.organization import organizations_table

# The name's searchable words on their own.
ORGANIZATION_NAME_WORDS: ColumnElement[object] = weighted_words(organizations_table.c.name, "A")

# Every searchable word: the name's (weight A), then the description's (weight B).
ORGANIZATION_SEARCH_VECTOR: ColumnElement[object] = ORGANIZATION_NAME_WORDS.op("||")(
    weighted_words(organizations_table.c.description, "B")
)


def map_organization_search_index() -> None:
    # GIN, attached to the table explicitly, as for account search (user_search_index.py).
    organizations_table.append_constraint(
        Index("ix_organizations_search", ORGANIZATION_SEARCH_VECTOR, postgresql_using="gin")
    )
