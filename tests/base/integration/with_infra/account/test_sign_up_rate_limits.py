"""
The sign-up limit through the real sign-up route (docs/plans/17-security.md, Step 1f; Decision 36):
a script signing up account after account from one IP address gets 429 with a fixed Retry-After,
a forged X-Forwarded-For header can't dodge it, and with the counts' store down sign-up answers 503
and creates nothing.

A small limit replaces the settings' default here (3 sign-ups per IP address, in a day rather than
an hour; Decision 63), so each
test takes a handful of requests and doesn't depend on .env. The test client reaches the app from
127.0.0.1, so every request in a test shares one IP address. Each test starts with every table
emptied (it_session), the rate-limit counts included.
"""

from collections.abc import Sequence

import httpx2
import pytest
from dishka import Provider, Scope, provide
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.base.core.common.entities.user import User
from app.base.core.common.services.rate_limiter import RateLimitRule
from app.base.inbound.http.errors.rules import SERVICE_UNAVAILABLE_MESSAGE
from app.base.outbound.auth_ctx.handlers.rate_limited_sign_up import SignUpRateLimits
from tests.base.integration.with_infra.account.constants import SIGN_UP_ENDPOINT
from tests.base.integration.with_infra.factories import (
    create_raw_email,
    create_raw_password,
    create_raw_phone_number,
    create_raw_username,
)
from tests.base.integration.with_infra.one_day_windows import ONE_DAY, ONE_DAY_S
from tests.base.integration.with_infra.unreachable_postgres import RateLimitStoreIsDown

pytestmark = pytest.mark.story("SEC.D1.AT.J1.A3")

_PER_IP = 3
_TOO_MANY_ATTEMPTS = "Too many attempts. Please try again later."


class _SmallSignUpLimit(Provider):
    """Replaces the limit built from RateLimitSettings with a small one, for short tests."""

    scope = Scope.APP

    @provide
    def provide_sign_up_rate_limits(self) -> SignUpRateLimits:
        # A day, not the real hour (Decision 63): a window starting part-way through a test would
        # weigh its earlier sign-ups a little less and let an extra one in.
        return SignUpRateLimits(per_ip=RateLimitRule(name="signup-per-ip", limit=_PER_IP, window=ONE_DAY))


@pytest.fixture
def it_di_overrides() -> Sequence[Provider]:
    return (_SmallSignUpLimit(),)


async def _sign_up(client: httpx2.AsyncClient, **headers: str) -> httpx2.Response:
    """One sign-up with a fresh username, email address and phone number, so each one can succeed."""
    payload = {
        "username": create_raw_username(),
        "email": create_raw_email(),
        "phone_number": create_raw_phone_number(),
        "password": create_raw_password(),
    }
    return await client.post(SIGN_UP_ENDPOINT, json=payload, headers=headers)


async def test_past_the_limit_sign_up_answers_429_with_a_fixed_retry_after(
    it_client: httpx2.AsyncClient, it_session: AsyncSession
) -> None:
    # 3 sign-ups from one address each create an account.
    for _ in range(_PER_IP):
        assert (await _sign_up(it_client)).status_code == 200

    refused = await _sign_up(it_client)

    # The 4th is refused: 429, told to wait the whole hour (a fixed value, never a countdown), with
    # the same fixed message as the login limits, and no 4th account is created.
    assert refused.status_code == 429
    assert refused.headers["Retry-After"] == str(ONE_DAY_S)
    assert refused.json()["message"] == _TOO_MANY_ATTEMPTS
    assert await it_session.scalar(select(func.count()).select_from(User)) == _PER_IP


async def test_a_forged_x_forwarded_for_header_doesnt_escape_the_limit(
    it_client: httpx2.AsyncClient, it_session: AsyncSession
) -> None:
    # SEC.D1.T5. No proxy is trusted in the test app (APP_TRUSTED_PROXIES is empty), so a script
    # claiming a fresh address in X-Forwarded-For on every request is still counted by the address
    # it really connects from (Step 0a).
    for number in range(_PER_IP):
        await _sign_up(it_client, **{"X-Forwarded-For": f"198.51.100.{number}"})

    refused = await _sign_up(it_client, **{"X-Forwarded-For": "198.51.100.200"})

    assert refused.status_code == 429


# Only this test swaps in the broken store: naming the it_di_overrides fixture in parametrize
# replaces its value for this one test.
@pytest.mark.parametrize("it_di_overrides", [(_SmallSignUpLimit(), RateLimitStoreIsDown())])
async def test_when_the_limit_store_is_down_sign_up_answers_503_and_creates_nothing(
    it_client: httpx2.AsyncClient, it_session: AsyncSession
) -> None:
    # Decision 36: sign-up fails closed, as login does. Without its count it can't tell a script
    # from a person, so nobody signs up until the store is back (503, "try again later"), rather
    # than letting a script create accounts without limit.
    refused = await _sign_up(it_client)

    assert refused.status_code == 503
    assert refused.json()["message"] == SERVICE_UNAVAILABLE_MESSAGE
    assert await it_session.scalar(select(func.count()).select_from(User)) == 0
