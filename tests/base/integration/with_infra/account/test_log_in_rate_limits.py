"""
The login limits through the real login route (docs/plans/17-security.md, Step 1d; Decisions 30 to
33): a burst of wrong passwords gets 429 with a fixed Retry-After, the same for a real and an
unknown username, and a forged X-Forwarded-For header can't dodge the per-IP limit.

Small limits replace the settings' defaults here (3 failed logins per username, 10 per IP address,
in a day rather than 15 minutes; Decision 63), so each test takes a handful of requests and
doesn't depend on .env. The test client reaches the app from 127.0.0.1, so every request in a
test shares one IP address. Each test starts with every table emptied (it_session), the rate-limit counts included.
"""

from collections.abc import Sequence

import httpx2
import pytest
from dishka import Provider, Scope, provide
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.base.core.common.services.rate_limiter import LoginRateLimits, RateLimitRule
from app.base.core.common.services.user import UserService
from app.base.inbound.http.errors.rules import SERVICE_UNAVAILABLE_MESSAGE
from app.base.outbound.auth_ctx.model import AuthSession
from tests.base.integration.with_infra.account.constants import LOG_IN_ENDPOINT, LOG_OUT_ENDPOINT
from tests.base.integration.with_infra.factories import create_raw_password, create_user_with_password
from tests.base.integration.with_infra.one_day_windows import ONE_DAY, ONE_DAY_S
from tests.base.integration.with_infra.unreachable_postgres import RateLimitStoreIsDown

_PER_USERNAME = 3
_PER_IP = 10
# A day, not the real 15 minutes (Decision 63): a window starting part-way through a test would weigh
# its earlier failures a little less and let an extra attempt in.
_WINDOW = ONE_DAY
_WRONG_PASSWORD = "Wrong-Password-1"
_TOO_MANY_ATTEMPTS = "Too many attempts. Please try again later."


class _SmallLoginLimits(Provider):
    """Replaces the limits built from RateLimitSettings with small ones, for short tests."""

    scope = Scope.APP

    @provide
    def provide_login_rate_limits(self) -> LoginRateLimits:
        return LoginRateLimits(
            per_username=RateLimitRule(name="login-per-username", limit=_PER_USERNAME, window=_WINDOW),
            per_ip=RateLimitRule(name="login-per-ip", limit=_PER_IP, window=_WINDOW),
        )


@pytest.fixture
def it_di_overrides() -> Sequence[Provider]:
    return (_SmallLoginLimits(),)


async def _log_in(client: httpx2.AsyncClient, identifier: str, password: str, **headers: str) -> httpx2.Response:
    return await client.post(LOG_IN_ENDPOINT, json={"identifier": identifier, "password": password}, headers=headers)


@pytest.mark.story("SEC.D1.AT.J1.A1")
async def test_past_the_username_limit_login_answers_429_with_a_fixed_retry_after(
    it_client: httpx2.AsyncClient, it_session: AsyncSession
) -> None:
    # 3 failures are let through to the password check, and each gets the usual 401.
    for _ in range(_PER_USERNAME):
        assert (await _log_in(it_client, "peter-parker", _WRONG_PASSWORD)).status_code == 401

    refused = await _log_in(it_client, "peter-parker", _WRONG_PASSWORD)

    # The 4th is refused: 429, told to wait the whole window (here a day; a fixed value, never a
    # countdown), with one fixed message that says nothing about which limit or how many are left.
    assert refused.status_code == 429
    assert refused.headers["Retry-After"] == str(ONE_DAY_S)
    assert refused.json()["message"] == _TOO_MANY_ATTEMPTS


@pytest.mark.story("SEC.D1.AT.J1.A1")
async def test_the_refusal_is_the_same_for_a_real_and_an_unknown_username(
    it_client: httpx2.AsyncClient, it_session: AsyncSession, it_user_service: UserService
) -> None:
    # A refusal that differed would tell an attacker which usernames exist (SEC.D3.T4).
    user = await create_user_with_password(it_user_service, raw_password=create_raw_password())
    it_session.add(user)
    await it_session.commit()
    for identifier in (user.username.value, "nobody-here"):
        for _ in range(_PER_USERNAME):
            await _log_in(it_client, identifier, _WRONG_PASSWORD)

    for_the_real_one = await _log_in(it_client, user.username.value, _WRONG_PASSWORD)
    for_the_unknown_one = await _log_in(it_client, "nobody-here", _WRONG_PASSWORD)

    assert for_the_real_one.status_code == for_the_unknown_one.status_code == 429
    assert for_the_real_one.json() == for_the_unknown_one.json()
    assert for_the_real_one.headers["Retry-After"] == for_the_unknown_one.headers["Retry-After"]


@pytest.mark.story("SEC.D1.AT.J1.A1")
async def test_a_refused_login_starts_no_session_even_with_the_right_password(
    it_client: httpx2.AsyncClient, it_session: AsyncSession, it_user_service: UserService
) -> None:
    # Once refused, even the right password is turned away before it's checked: no session row.
    password = create_raw_password()
    user = await create_user_with_password(it_user_service, raw_password=password)
    it_session.add(user)
    await it_session.commit()
    for _ in range(_PER_USERNAME):
        await _log_in(it_client, user.username.value, _WRONG_PASSWORD)

    refused = await _log_in(it_client, user.username.value, password)

    assert refused.status_code == 429
    assert await it_session.scalar(select(func.count()).select_from(AuthSession)) == 0


@pytest.mark.story("SEC.D1.AT.J1.A2")
async def test_past_the_ip_limit_login_answers_429_whatever_the_username(
    it_client: httpx2.AsyncClient, it_session: AsyncSession
) -> None:
    # One common password tried against many usernames from one address: each username fails
    # once, so only the address's count fills.
    for number in range(_PER_IP):
        assert (await _log_in(it_client, f"guess-{number}x", _WRONG_PASSWORD)).status_code == 401

    refused = await _log_in(it_client, "guess-last", _WRONG_PASSWORD)

    assert refused.status_code == 429
    assert refused.headers["Retry-After"] == str(ONE_DAY_S)


@pytest.mark.story("SEC.D1.AT.J1.A2")
async def test_a_forged_x_forwarded_for_header_doesnt_escape_the_ip_limit(
    it_client: httpx2.AsyncClient, it_session: AsyncSession
) -> None:
    # SEC.D1.T5. No proxy is trusted in the test app (APP_TRUSTED_PROXIES is empty), so a client
    # claiming a fresh address in X-Forwarded-For on every request is still counted by the address
    # it really connects from (Step 0a).
    for number in range(_PER_IP):
        await _log_in(it_client, f"guess-{number}x", _WRONG_PASSWORD, **{"X-Forwarded-For": f"198.51.100.{number}"})

    refused = await _log_in(it_client, "guess-last", _WRONG_PASSWORD, **{"X-Forwarded-For": "198.51.100.200"})

    assert refused.status_code == 429


@pytest.mark.story("SEC.D1.AT.J1.A1")
@pytest.mark.story("SEC.D1.AT.J1.A2")
async def test_a_successful_login_clears_the_username_and_returns_its_ip_hit(
    it_client: httpx2.AsyncClient, it_session: AsyncSession, it_user_service: UserService
) -> None:
    # 2 failures, then the owner logs in: the username's count is cleared, so 3 more failures are
    # let through to the password check (401) before the next is refused.
    password = create_raw_password()
    user = await create_user_with_password(it_user_service, raw_password=password)
    it_session.add(user)
    await it_session.commit()
    for _ in range(2):
        await _log_in(it_client, user.username.value, _WRONG_PASSWORD)
    assert (await _log_in(it_client, user.username.value, password)).status_code == 200
    # Logged in now, so log out again (the same client keeps the cookie), as the owner would.
    await it_client.delete(LOG_OUT_ENDPOINT)

    for _ in range(_PER_USERNAME):
        assert (await _log_in(it_client, user.username.value, _WRONG_PASSWORD)).status_code == 401
    assert (await _log_in(it_client, user.username.value, _WRONG_PASSWORD)).status_code == 429


# Only this test swaps in the broken store: naming the it_di_overrides fixture in parametrize
# replaces its value for this one test.
@pytest.mark.parametrize("it_di_overrides", [(_SmallLoginLimits(), RateLimitStoreIsDown())])
@pytest.mark.story("SEC.D1.AT.J1.A1")
async def test_when_the_limit_store_is_down_login_answers_503_and_checks_no_password(
    it_client: httpx2.AsyncClient, it_session: AsyncSession, it_user_service: UserService
) -> None:
    # Plan Decision 7: login fails closed. Without its counts it can't tell a guesser from the
    # owner, so it turns everyone away for now (503, "try again later") rather than allowing
    # unlimited guessing. Even the right password starts no session.
    password = create_raw_password()
    user = await create_user_with_password(it_user_service, raw_password=password)
    it_session.add(user)
    await it_session.commit()

    refused = await _log_in(it_client, user.username.value, password)

    assert refused.status_code == 503
    assert refused.json()["message"] == SERVICE_UNAVAILABLE_MESSAGE
    assert await it_session.scalar(select(func.count()).select_from(AuthSession)) == 0
