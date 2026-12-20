"""
The absolute session lifetime through the real app and database (docs/plans/17-security.md,
Step 2b; Decision 53).

SEC.D2.AT.J1.A6, an abuse case: an attacker who has stolen a session cookie wants to keep it alive
for ever by using it every few minutes, so that they keep acting as the user long after they stole
it. It's stopped by an absolute lifetime: however often it's used, a session ends
SESSION_ABSOLUTE_TTL_MIN (8 hours by default) after its login. The timer's rules are proved in
tests/base/unit/outbound/auth_ctx/test_utc_timer.py; these tests prove the pieces around them: the
login stores when it happened (`created_at`), a session past its deadline is refused on a real
request, and a renewal near the deadline stops at it.

Each test logs in for real, then moves the session's times back in the database, standing in for
the hours a real session would take, as the original author's renewal test does
(tests/base/integration/with_infra/users/test_session_renewal.py).
"""

from datetime import timedelta
from typing import cast

import httpx2
import pytest
from fastapi import FastAPI
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.base.core.common.services.user import UserService
from app.base.core.common.value_objects.utc_datetime import UtcDatetime
from app.base.main.config.settings import SessionSettings
from app.base.outbound.auth_ctx.model import AuthSession
from tests.base.integration.with_infra.account.constants import PROFILE_ENDPOINT
from tests.base.integration.with_infra.authentication import authenticate
from tests.base.integration.with_infra.factories import (
    create_raw_now,
    create_raw_password,
    create_user_with_password,
)

pytestmark = pytest.mark.story("SEC.D2.AT.J1.A6")

# How far apart the app's clock and the test's may be within one test.
_CLOCK_TOLERANCE = timedelta(seconds=5)


async def _log_in_new_user(client: httpx2.AsyncClient, it_session: AsyncSession, it_user_service: UserService) -> None:
    password = create_raw_password()
    user = await create_user_with_password(it_user_service, raw_password=password)
    it_session.add(user)
    await it_session.commit()
    await authenticate(client, user.username.value, password)


async def _session_settings(app: FastAPI) -> SessionSettings:
    """The session settings the app runs with, from its own container, so the tests follow them."""
    return cast(SessionSettings, await app.state.dishka_container.get(SessionSettings))


def _absolute_ttl(settings: SessionSettings) -> timedelta:
    """
    The absolute lifetime the app runs with. It's on in the app under test, as by default:
    SESSION_ABSOLUTE_TTL_ENABLED=false (Decision 55) would make it None.
    """
    absolute_ttl = settings.absolute_ttl
    assert absolute_ttl is not None, "these tests need the absolute session lifetime switched on"
    return absolute_ttl


async def test_logging_in_stores_when_the_session_started(
    it_client: httpx2.AsyncClient,
    it_session: AsyncSession,
    it_user_service: UserService,
) -> None:
    before = create_raw_now()

    await _log_in_new_user(it_client, it_session, it_user_service)

    auth_session = (await it_session.execute(select(AuthSession))).scalar_one()
    assert abs(auth_session.created_at.value - before) < _CLOCK_TOLERANCE


async def test_a_session_used_all_along_is_refused_past_its_absolute_lifetime(
    it_client: httpx2.AsyncClient,
    it_session: AsyncSession,
    it_user_service: UserService,
    it_fastapi_app: FastAPI,
) -> None:
    # The stolen cookie kept busy: its idle limit is minutes away, as if it was used a moment ago,
    # but its login was just over the absolute lifetime ago.
    settings = await _session_settings(it_fastapi_app)
    await _log_in_new_user(it_client, it_session, it_user_service)
    auth_session = (await it_session.execute(select(AuthSession))).scalar_one()
    auth_session.created_at = UtcDatetime(create_raw_now() - _absolute_ttl(settings) - timedelta(seconds=1))
    auth_session.expiration = UtcDatetime(create_raw_now() + settings.ttl)
    await it_session.commit()

    r = await it_client.get(PROFILE_ENDPOINT)

    # 401, as for any session that has ended: the user logs in again.
    assert r.status_code == 401


async def test_a_renewal_near_the_deadline_stops_at_it(
    it_client: httpx2.AsyncClient,
    it_session: AsyncSession,
    it_user_service: UserService,
    it_fastapi_app: FastAPI,
) -> None:
    # A session in the last part of its idle time is renewed by the next request (the original
    # author's rule), but its login was nearly the absolute lifetime ago: the renewal can extend it
    # only to the deadline, not a full idle period.
    settings = await _session_settings(it_fastapi_app)
    await _log_in_new_user(it_client, it_session, it_user_service)
    auth_session = (await it_session.execute(select(AuthSession))).scalar_one()
    absolute_ttl = _absolute_ttl(settings)
    created_at = create_raw_now() - absolute_ttl + timedelta(seconds=30)
    refresh_window = settings.ttl * settings.REFRESH_THRESHOLD_RATIO
    auth_session.created_at = UtcDatetime(created_at)
    # Inside the refresh window, so the request renews it, and always before the deadline 30 seconds
    # away. A long idle limit needs the 15 seconds: with SESSION_TTL_MIN=60, a quarter of the window
    # is 3 minutes, past the deadline, and there would be nothing left to extend.
    time_left = min(refresh_window / 4, timedelta(seconds=15))
    auth_session.expiration = UtcDatetime(create_raw_now() + time_left)
    await it_session.commit()

    r = await it_client.get(PROFILE_ENDPOINT)

    assert r.status_code == 200
    await it_session.refresh(auth_session)
    assert auth_session.expiration.value == created_at + absolute_ttl
