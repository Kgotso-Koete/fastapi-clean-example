"""
Parameter pollution (docs/plans/17-security.md, Step 1j; SEC.D1.T6; SEC.D1.AT.J3.A1).

The attack: send one query parameter twice, `?limit=1&limit=99999`, hoping the validation checks
one copy while the code uses the other, so a value validation would refuse slips through. Express
apps need a guard for this (the `hpp` package), because Express hands the code both values.

FastAPI needs none, and these tests pin why: a parameter that takes one value reads exactly one,
the last one sent (Starlette keeps the last value for each name, and FastAPI reads it with .get).
Validation checks that value, and the route gets that same value, so the two can never differ.
Nothing here was built for plan 17; this file is the story's proof, so a future FastAPI or
Starlette upgrade that changed it would be caught.

The route is the real GET /users/, as an admin, because its `limit` must be from 1 to 2^31 - 1
and the response says back which limit it used. `limit=0` is the value validation refuses.
"""

import httpx2
import pytest

from app.base.core.common.entities.user import User
from tests.base.integration.with_infra.users.constants import USERS_ENDPOINT

pytestmark = pytest.mark.story("SEC.D1.AT.J3.A1")


async def test_the_last_copy_of_a_repeated_parameter_is_the_one_validated_and_used(
    it_client: httpx2.AsyncClient,
    it_admin: User,
) -> None:
    # A refused value first, a valid one last: only the last is read, so the request is accepted,
    # and the limit the route used is that same last value.
    r = await it_client.get(USERS_ENDPOINT, params=[("limit", "0"), ("limit", "2")])

    assert r.status_code == 200
    assert r.json()["limit"] == 2


async def test_a_refused_last_copy_is_refused_even_after_a_valid_one(
    it_client: httpx2.AsyncClient,
    it_admin: User,
) -> None:
    # The other way round: a valid value can't sneak a refused one past validation. The last copy
    # is the one checked, and the error names it.
    r = await it_client.get(USERS_ENDPOINT, params=[("limit", "2"), ("limit", "0")])

    assert r.status_code == 422
    [error] = r.json()["detail"]
    assert error["loc"] == ["query", "limit"]
    assert error["input"] == "0"
