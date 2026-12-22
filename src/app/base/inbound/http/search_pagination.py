"""
The paging every search route takes (docs/plans/11-search.md, Step 2; Decision 4;
SCH.D1.US.J1.A1).

A search runs on every keystroke, and ranking the matches costs the database more with every
match, so each search request has a ceiling the lists don't:
- `limit`: 1 to 100, 20 by default;
- `offset + limit`: at most 10,000. That is Elasticsearch's own default ceiling for a page
  (`index.max_result_window`), so a request gets the same answer on either search backend.

Anything outside is 422, like any other malformed query parameter. In base's inbound, beside the
other helpers every unit's routes share, so Organizations' search route uses it too.
"""

from typing import Annotated

from fastapi import Query
from fastapi.exceptions import RequestValidationError

from app.base.core.queries.query_support.offset_pagination import OffsetPaginationParams

SEARCH_DEFAULT_LIMIT = 20
SEARCH_MAX_LIMIT = 100
SEARCH_MAX_DEPTH = 10_000


def search_pagination(
    limit: Annotated[int, Query(ge=1, le=SEARCH_MAX_LIMIT)] = SEARCH_DEFAULT_LIMIT,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> OffsetPaginationParams:
    """The page a search route asks for, as a route dependency: `Depends(search_pagination)`."""
    # FastAPI has already checked each parameter on its own (Query's ge and le). This rule needs
    # both, so it's raised the way FastAPI raises its own: a RequestValidationError, which FastAPI
    # answers with the same 422 shape, pointing at `offset`.
    if offset + limit > SEARCH_MAX_DEPTH:
        raise RequestValidationError(
            [
                {
                    "type": "value_error",
                    "loc": ("query", "offset"),
                    "msg": f"offset + limit must be at most {SEARCH_MAX_DEPTH}",
                    "input": offset,
                }
            ]
        )
    return OffsetPaginationParams(limit=limit, offset=offset)
