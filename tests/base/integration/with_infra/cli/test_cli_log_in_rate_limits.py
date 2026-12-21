"""
The CLI login's limit per username, through the real CLI and the real Postgres store
(docs/plans/17-security.md, Step 1e; Decision 35).

SEC.D1.AT.J1.A1 refuses attempts past the limit "over HTTP and the CLI alike", and both count under
one rule, so an attacker can't get the limit's worth of guesses over HTTP and the same again
through the CLI. The limit is the deployment's own (RATE_LIMIT_LOGIN_PER_USERNAME, read here the
way the CLI reads it), so these tests don't depend on its value. Each test starts with every table
emptied (it_session), the rate-limit counts included.
"""

import asyncio
from collections.abc import Sequence

import httpx2
import pytest
from click.testing import CliRunner, Result
from dishka import Provider
from sqlalchemy.ext.asyncio import AsyncSession

from app.base.core.common.entities.user import User
from app.base.main.cli.root_group import root_group
from app.base.main.config.loader import load_rate_limit_settings
from tests.base.integration.with_infra.account.constants import LOG_IN_ENDPOINT
from tests.base.integration.with_infra.one_day_windows import ONE_DAY_S

pytestmark = pytest.mark.story("SEC.D1.AT.J1.A1")

_WRONG_PASSWORD = "Wrong-Password-1"
_TOO_MANY_ATTEMPTS = "Too many attempts. Please try again later."


@pytest.fixture
def it_di_overrides(monkeypatch: pytest.MonkeyPatch) -> Sequence[Provider]:
    """
    A one-day login window (Decision 63), set in the environment, where the web app and the CLI
    both read it: a window starting part-way through a test would weigh its earlier failures a
    little less and let an extra attempt in (it did, at 18:00:00 on 2026-12-07). Set here because
    the shared it_fastapi_app asks for this fixture before it builds the app; no provider changes.
    """
    monkeypatch.setenv("RATE_LIMIT_LOGIN_WINDOW_S", str(ONE_DAY_S))
    return ()


def _cli_users_list(username: str, password: str) -> Result:
    # One CLI run, as an operator types it: log in, then list the users.
    return CliRunner().invoke(root_group, ["--username", username, "--password", password, "users", "list"])


def test_past_the_username_limit_the_cli_refuses_even_the_right_password(
    it_session: AsyncSession, it_cli_admin: User, it_cli_raw_password: str
) -> None:
    limit = load_rate_limit_settings().LOGIN_PER_USERNAME
    for _ in range(limit):
        failed = _cli_users_list(it_cli_admin.username.value, _WRONG_PASSWORD)
        assert failed.exit_code == 1
        assert "Invalid username or password" in failed.output

    refused = _cli_users_list(it_cli_admin.username.value, it_cli_raw_password)

    # Refused before the password is checked, with the HTTP login's message, and nothing listed.
    assert refused.exit_code == 1
    assert _TOO_MANY_ATTEMPTS in refused.output
    assert "Invalid username or password" not in refused.output


async def test_failed_http_logins_count_toward_the_cli_login(
    it_client: httpx2.AsyncClient, it_session: AsyncSession, it_cli_admin: User, it_cli_raw_password: str
) -> None:
    # The attacker spends the whole limit over HTTP, then tries the CLI with the right password.
    limit = load_rate_limit_settings().LOGIN_PER_USERNAME
    for _ in range(limit):
        response = await it_client.post(
            LOG_IN_ENDPOINT, json={"identifier": it_cli_admin.username.value, "password": _WRONG_PASSWORD}
        )
        assert response.status_code == 401

    # The CLI starts its own event loop (asyncio.run), which can't run inside this test's, so it
    # runs in a worker thread, as a separate terminal would run it alongside the web app.
    refused = await asyncio.to_thread(_cli_users_list, it_cli_admin.username.value, it_cli_raw_password)

    assert refused.exit_code == 1
    assert _TOO_MANY_ATTEMPTS in refused.output
