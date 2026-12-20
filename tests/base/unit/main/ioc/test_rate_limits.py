"""
The request limits' real windows: a minute and an hour (docs/plans/17-security.md, Step 1g;
Decision 4).

The integration tests give every limit a one-day window (Decision 63), so a window starting
part-way through a test can't let an extra request in. That leaves the real lengths to be pinned
here, where nothing is counted, by asking the web app's provider for the rules it builds.
"""

from datetime import timedelta

import pytest
from dishka import make_async_container

from app.base.inbound.http.request_limits_middleware import RequestRateLimits
from app.base.main.config.settings import RateLimitSettings
from app.base.main.ioc.rate_limits import WebRateLimitProvider


@pytest.mark.story("SEC.D1.AT.J2.A1")
@pytest.mark.story("SEC.D1.AT.J2.A4")
async def test_the_request_limits_count_per_minute_and_per_hour() -> None:
    # skip_validation: only this provider is listed, so dishka would otherwise refuse the container
    # for its other bindings' missing dependencies (LogIn, the store), which this test never asks for.
    container = make_async_container(
        WebRateLimitProvider(), context={RateLimitSettings: RateLimitSettings()}, skip_validation=True
    )

    limits = await container.get(RequestRateLimits)
    await container.close()

    minute, hour = timedelta(minutes=1), timedelta(hours=1)
    assert [rule.window for rule in limits.per_ip] == [minute, hour]
    assert [rule.window for rule in limits.per_api_key] == [minute, hour]
