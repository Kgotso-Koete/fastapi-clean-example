"""
The paging every search route takes (docs/plans/11-search.md, Step 2; Decision 4).

A search runs on every keystroke, so each request has a ceiling: `limit` is 1 to 100 (default
20), and `offset + limit` is at most 10,000, Elasticsearch's own default ceiling
(`index.max_result_window`), so both backends give the same answer to the same request. Anything
outside is 422, the same answer FastAPI gives any other malformed query parameter. The lists keep
their own, wider limits.

These tests build a small FastAPI app with one route that takes the dependency and echoes the
page back, and call it with a client, the way the middleware tests do.
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated

import httpx2
import pytest
from fastapi import Depends, FastAPI

from app.base.core.queries.query_support.offset_pagination import OffsetPaginationParams
from app.base.inbound.http.search_pagination import (
    SEARCH_DEFAULT_LIMIT,
    SEARCH_MAX_DEPTH,
    SEARCH_MAX_LIMIT,
    search_pagination,
)

pytestmark = pytest.mark.story("SCH.D1.US.J1.A1")


def _make_app() -> FastAPI:
    """A stand-in app whose one route echoes the page the dependency built."""
    app = FastAPI()

    @app.get("/search/")
    async def search(page: Annotated[OffsetPaginationParams, Depends(search_pagination)]) -> dict[str, int]:
        return {"limit": page.limit, "offset": page.offset}

    return app


@asynccontextmanager
async def _client() -> AsyncIterator[httpx2.AsyncClient]:
    transport = httpx2.ASGITransport(app=_make_app())
    async with httpx2.AsyncClient(transport=transport, base_url="http://test") as client:
        yield client


def test_the_limits_are_20_by_default_100_at_most_and_10000_deep() -> None:
    assert SEARCH_DEFAULT_LIMIT == 20
    assert SEARCH_MAX_LIMIT == 100
    assert SEARCH_MAX_DEPTH == 10_000


async def test_no_paging_parameters_give_the_first_page_of_20() -> None:
    async with _client() as client:
        response = await client.get("/search/")

    assert response.status_code == 200
    assert response.json() == {"limit": 20, "offset": 0}


@pytest.mark.parametrize("limit", [1, 100])
async def test_a_limit_from_1_to_100_is_accepted(limit: int) -> None:
    async with _client() as client:
        response = await client.get("/search/", params={"limit": limit})

    assert response.status_code == 200
    assert response.json() == {"limit": limit, "offset": 0}


@pytest.mark.parametrize("limit", [0, 101])
async def test_a_limit_outside_1_to_100_is_422(limit: int) -> None:
    async with _client() as client:
        response = await client.get("/search/", params={"limit": limit})

    assert response.status_code == 422


async def test_a_negative_offset_is_422() -> None:
    async with _client() as client:
        response = await client.get("/search/", params={"offset": -1})

    assert response.status_code == 422


async def test_offset_plus_limit_of_10000_is_accepted() -> None:
    # The last page Elasticsearch would still answer by default.
    async with _client() as client:
        response = await client.get("/search/", params={"offset": 9990, "limit": 10})

    assert response.status_code == 200
    assert response.json() == {"limit": 10, "offset": 9990}


async def test_offset_plus_limit_over_10000_is_422_naming_the_offset() -> None:
    # One past the ceiling. The 422 has FastAPI's usual validation shape and points at `offset`,
    # so a client sees which parameter to change.
    async with _client() as client:
        response = await client.get("/search/", params={"offset": 9991, "limit": 10})

    assert response.status_code == 422
    assert [error["loc"] for error in response.json()["detail"]] == [["query", "offset"]]
