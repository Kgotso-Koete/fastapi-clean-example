"""
SQL text sent to the app is refused or stored as plain text, never run (docs/plans/17-security.md,
Step 3e).

SEC.D3.AT.J2.A1, an abuse case: an attacker wants to put SQL into a value they send, such as a
username, a description or a sort field, so that they read or change data they shouldn't. Every
value reaches Postgres as a bound parameter, sent apart from the SQL text, so Postgres treats it as
data however it's written; a sort field, which can't be a parameter, is checked against a fixed list
first. These tests send the classic attack strings through the real routes and the real database.

Built before plan 17, so these tests pass on their first run: no RED possible.
"""

import httpx2
import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.base.core.common.entities.user import User
from tests.base.integration.with_infra.account.constants import PROFILE_ENDPOINT
from tests.base.integration.with_infra.users.constants import USERS_ENDPOINT

pytestmark = pytest.mark.story("SEC.D3.AT.J2.A1")

_SQL_TEXT = "' OR 1=1 --; DROP TABLE users; --"


async def test_a_sort_field_holding_sql_is_refused_and_the_table_is_untouched(
    it_client: httpx2.AsyncClient, it_admin: User
) -> None:
    refused = await it_client.get(USERS_ENDPOINT, params={"sorting_field": "username; DROP TABLE users"})

    # 422, refused by the route's own check before any query runs.
    assert refused.status_code == 422
    # The table is still there, with its one user.
    listed = await it_client.get(USERS_ENDPOINT)
    assert listed.status_code == 200
    assert [user["username"] for user in listed.json()["users"]] == [it_admin.username.value]


async def test_sql_text_in_a_description_is_stored_and_returned_exactly_as_sent(
    it_client: httpx2.AsyncClient, it_session: AsyncSession, it_admin: User
) -> None:
    # A description may hold quotes and dashes, so the text passes its rules and is saved.
    response = await it_client.patch(PROFILE_ENDPOINT, json={"description": _SQL_TEXT})

    assert response.status_code == 200
    assert response.json()["description"] == _SQL_TEXT
    # Read back from Postgres: stored as text, character for character, and nothing ran (the
    # users table still answers).
    await it_session.refresh(it_admin)
    assert it_admin.description is not None
    assert it_admin.description.value == _SQL_TEXT
