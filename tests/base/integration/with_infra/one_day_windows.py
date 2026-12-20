"""
One-day windows for the integration tests that count across several requests
(docs/plans/17-security.md, Decision 63).

Every limit counts in windows that start at fixed clock times: a minute's at every whole minute, 15
minutes' at :00, :15, :30 and :45. When a new window starts, the previous one still counts, weighted
by how much of it is still in view and rounded down (the sliding window, Decision 23). So a test that
makes 10 failures and expects the 11th refused fails if a window starts between them: the 10
failures weigh 9.9, rounded down to 9, and the 11th gets through. That is right in production, and
it made a test fail at random once (at 18:00:00, 2026-12-07).

With one-day windows, the only start is midnight UTC, so a test would have to run across it to see
one. The tests still use the real clock and the real store.
"""

from datetime import timedelta
from typing import Final

from dishka import Provider, Scope, provide

from app.base.core.common.services.rate_limiter import RateLimitRule
from app.base.inbound.http.request_limits_middleware import RequestRateLimits
from app.base.main.config.settings import RateLimitSettings

ONE_DAY: Final[timedelta] = timedelta(days=1)
# For RateLimitSettings' *_WINDOW_S settings and the Retry-After a refusal answers with.
ONE_DAY_S: Final[int] = int(ONE_DAY.total_seconds())


class OneDayRequestLimits(Provider):
    """
    The request limits with every window a day long. Their windows are a minute and an hour, fixed in
    WebRateLimitProvider rather than settings, so a test replaces the rules themselves. The limits
    are still the settings' REQUESTS_PER_* numbers, and the names the real rules' own, so each still
    keeps its own count. Pass it to make_app_with_public_api, after the app's own providers.
    """

    scope = Scope.APP

    @provide
    def provide_request_rate_limits(self, settings: RateLimitSettings) -> RequestRateLimits:
        return RequestRateLimits(
            per_ip=(
                RateLimitRule("requests-per-ip-per-minute", settings.REQUESTS_PER_IP_PER_MINUTE, ONE_DAY),
                RateLimitRule("requests-per-ip-per-hour", settings.REQUESTS_PER_IP_PER_HOUR, ONE_DAY),
            ),
            per_api_key=(
                RateLimitRule("requests-per-key-per-minute", settings.REQUESTS_PER_KEY_PER_MINUTE, ONE_DAY),
                RateLimitRule("requests-per-key-per-hour", settings.REQUESTS_PER_KEY_PER_HOUR, ONE_DAY),
            ),
        )
