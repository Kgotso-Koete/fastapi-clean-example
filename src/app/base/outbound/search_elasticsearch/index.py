"""
What every Elasticsearch search index shares (docs/plans/11-search.md, Decisions 9 and 11).

Matching: every typed word must match the start of a word, in any order, the rule Postgres's
search follows too (SCH.D1.US.J1.A1). Elasticsearch's own `search_as_you_type` field can't do it,
because its query matches only the LAST word as a prefix (Decision 9). So each searchable field is
stored through an analyzer that cuts it into words the way SearchQuery does (every character that
isn't a letter or a digit becomes a space), lowercases them, and keeps every prefix of each word,
2 to 20 letters long: `tony-stark` is stored as to, ton, tony, st, sta, star, stark. What is typed
goes through the same steps without the prefixes ("At search time, just search for the terms the
user has typed in", Elasticsearch's edge n-gram page), so a typed `ton` meets a stored `ton`.
A typed word over 20 letters is cut to its first 20, since no longer prefix is stored: the one
known difference from Postgres, which matches it in full (Decision 9).

Order: each document also stores its id as a `keyword`, sorted after the score, so equal matches
keep one order across pages and replicas (Decision 11).

Naming: searches use an alias, a fixed name pointing at the current index. create_index() makes a
new, empty index and moves the alias onto it at once, for tests that start from nothing.
rebuild_index() is what `search reindex` uses (Step 12): it fills the new index under its own name
first, so searches keep answering from the old one throughout, then deletes the old index and moves
the alias in one request.
"""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any, Final
from uuid import uuid4

from elasticsearch import AsyncElasticsearch

_ANALYSIS: Final[dict[str, Any]] = {
    "char_filter": {
        # Java's regular expressions: \p{L} is any letter, \p{N} any digit, in any script (Zoë's ë
        # is a letter), the same as Python's str.isalnum() in SearchQuery.
        "letters_and_digits_only": {"type": "pattern_replace", "pattern": "[^\\p{L}\\p{N}]+", "replacement": " "},
    },
    "filter": {
        "word_prefixes": {"type": "edge_ngram", "min_gram": 2, "max_gram": 20},
        "first_20_letters": {"type": "truncate", "length": 20},
    },
    "analyzer": {
        # How a stored field is cut into searchable prefixes.
        "search_words": {
            "type": "custom",
            "char_filter": ["letters_and_digits_only"],
            "tokenizer": "whitespace",
            "filter": ["lowercase", "word_prefixes"],
        },
        # How the typed words are read: the same steps, without the prefixes.
        "search_words_typed": {
            "type": "custom",
            "char_filter": ["letters_and_digits_only"],
            "tokenizer": "whitespace",
            "filter": ["lowercase", "first_20_letters"],
        },
    },
}

# The mapping of every field a person types against.
SEARCHABLE_TEXT: Final[dict[str, str]] = {
    "type": "text",
    "analyzer": "search_words",
    "search_analyzer": "search_words_typed",
}

# Every document's id, stored again as a keyword so it can be sorted on (Decision 11).
ID_KEYWORD: Final[dict[str, str]] = {"type": "keyword"}


@dataclass(frozen=True, slots=True, kw_only=True)
class IndexSpec:
    """One search index: the alias searches use, and its fields besides `id`."""

    alias: str
    searchable_fields: tuple[str, ...]

    @property
    def mappings(self) -> dict[str, Any]:
        properties: dict[str, Any] = {"id": ID_KEYWORD}
        properties.update(dict.fromkeys(self.searchable_fields, SEARCHABLE_TEXT))
        return {"properties": properties}


async def create_index(client: AsyncElasticsearch, spec: IndexSpec) -> str:
    """
    Makes a new, empty index for `spec`, points its alias at it, deletes the index the alias
    pointed at before, and returns the new index's name.
    """
    new_index = f"{spec.alias}-{uuid4().hex}"
    await client.indices.create(index=new_index, settings={"analysis": _ANALYSIS}, mappings=spec.mappings)
    old_indexes = await _indexes_behind(client, spec.alias)
    # One request, so the alias is never missing between the two actions.
    await client.indices.update_aliases(
        actions=[
            *({"remove": {"index": old, "alias": spec.alias}} for old in old_indexes),
            {"add": {"index": new_index, "alias": spec.alias}},
        ]
    )
    for old in old_indexes:
        await client.indices.delete(index=old)
    return new_index


async def rebuild_index(
    client: AsyncElasticsearch,
    spec: IndexSpec,
    fill: Callable[[str], Awaitable[int]],
) -> int:
    """
    Rebuilds `spec`'s index without searches ever going without one (docs/plans/11-search.md,
    Step 12; SCH.D4.OP.J1.A2), and returns how many documents `fill` wrote.

    1. A new index, under its own name: the alias still points at the old one, so searches keep
       answering from it.
    2. `fill` writes every document into the new index, by that name.
    3. A refresh, so the new documents are searchable the moment the alias moves.
    4. One request deletes the old index (`remove_index`, which Elasticsearch runs before any other
       action in the request) and points the alias at the new one: the actions are applied as one
       (https://www.elastic.co/docs/manage-data/data-store/aliases, "Multiple actions").
    """
    new_index = f"{spec.alias}-{uuid4().hex}"
    await client.indices.create(index=new_index, settings={"analysis": _ANALYSIS}, mappings=spec.mappings)
    documents = await fill(new_index)
    await client.indices.refresh(index=new_index)
    old_indexes = await _indexes_behind(client, spec.alias)
    await client.indices.update_aliases(
        actions=[
            *({"remove_index": {"index": old}} for old in old_indexes),
            {"add": {"index": new_index, "alias": spec.alias}},
        ]
    )
    return documents


async def _indexes_behind(client: AsyncElasticsearch, alias: str) -> list[str]:
    if not await client.indices.exists_alias(name=alias):
        return []
    return list((await client.indices.get_alias(name=alias)).keys())
