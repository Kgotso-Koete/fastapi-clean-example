"""
What account search matches against, and the index that makes it fast (docs/plans/11-search.md,
Decisions 5 to 8; SCH.D2.AD.J1.A1).

The searchable words of an account are its username's and its email address's (text_search.py
says how a column becomes words): `tony-stark` is the words tony and stark, and
`charles.xavier@xmen.org` is charles, xavier, xmen and org. The username's words weigh more than
the email address's (weights 'A' and 'B'), so a username match ranks first (Decision 8).

The expression is written once, here, and used by both the index and SqlaUserSearch: Postgres
uses an expression index only for a query that repeats the same expression (Decision 7).

The index lives beside the users table's own mapping instead of inside it, so the original
author's `users` mapping is untouched, and dropping the index restores the table exactly (AGENTS.md
Clause 10.1). map_tables() calls map_user_search_index(), so Alembic sees the index and `make
migration` generates it (Clause 7.7).
"""

from sqlalchemy import ColumnElement, Index

from app.base.outbound.persistence_sqla.mappings.user import users_table
from app.base.outbound.persistence_sqla.text_search import weighted_words

# The account's searchable words: the username's (weight A), then the email address's (weight B).
USER_SEARCH_VECTOR: ColumnElement[object] = weighted_words(users_table.c.username, "A").op("||")(
    weighted_words(users_table.c.email, "B")
)


def map_user_search_index() -> None:
    # GIN is "the preferred text search index type" (PostgreSQL 18 documentation, 12.9). Attached to
    # the table explicitly: SQLAlchemy finds an index's table by itself only through a simple
    # expression such as func.lower(column), not through this nested one.
    users_table.append_constraint(Index("ix_users_search", USER_SEARCH_VECTOR, postgresql_using="gin"))
