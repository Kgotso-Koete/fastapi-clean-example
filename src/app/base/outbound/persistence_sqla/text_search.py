"""
The pieces every Postgres search is built from (docs/plans/11-search.md, Decisions 5 to 8), shared
by account search (base) and organization search (the Organizations module).

- SEARCH_CONFIG: the `simple` text-search configuration, which lowercases words and never stems
  them, because names aren't prose (Decision 5).
- weighted_words(): a column's searchable words, after every character that isn't a letter or a
  digit has become a space, so `charles.xavier@xmen.org` is the words charles, xavier, xmen and org.
  SearchQuery applies the same rule to what is typed (Decision 6).
- prefix_tsquery_text(): the typed words as a tsquery every word must match the start of.

An expression index is used only by a query that repeats its expression exactly (Decision 7), so
every constant here is written into the SQL as a literal, never sent as a parameter.
"""

from typing import Any

from sqlalchemy import ColumnElement, cast, func, literal_column

# Importing from SQLAlchemy's Postgres dialect also registers its text-search functions, without
# which func.to_tsvector() raises CompileError.
from sqlalchemy.dialects.postgresql import REGCONFIG

from app.base.core.common.value_objects.search_query import SearchQuery

# Postgres's text-search configuration, lowercase and no stemming: `'simple'::regconfig`.
SEARCH_CONFIG: ColumnElement[Any] = cast(literal_column("'simple'"), REGCONFIG)

# Every run of characters that isn't a letter or a digit ([:alnum:] is Unicode-aware here).
_NOT_A_LETTER_OR_DIGIT: ColumnElement[str] = literal_column("'[^[:alnum:]]+'")


def _words(column: ColumnElement[str]) -> ColumnElement[str]:
    """The column's text with every run of non-letters and non-digits turned into one space."""
    return func.regexp_replace(column, _NOT_A_LETTER_OR_DIGIT, literal_column("' '"), literal_column("'g'"))


def weighted_words(column: ColumnElement[str], weight: str) -> ColumnElement[object]:
    """The column's searchable words as a tsvector, each labelled with `weight` ('A' ranks highest)."""
    return func.setweight(func.to_tsvector(SEARCH_CONFIG, _words(column)), literal_column(f"'{weight}'"))


def prefix_tsquery_text(query: SearchQuery) -> str:
    """
    The tsquery text every word must match the start of: `'mid':* & 'sun':*`.

    Only `to_tsquery` can match the start of a word (Decision 5). Its input has an operator syntax
    of its own, so it's built from SearchQuery's words, which hold only letters and digits
    (Decision 6), and each word is quoted, as Mastodon quotes its terms: a character Postgres's
    parser ignores then just drops that word, instead of leaving a stray `:*` that would be a syntax
    error. The result is sent as one bound parameter, never pasted into the SQL.
    """
    return " & ".join(f"'{word}':*" for word in query.words)
