"""
Every binding the abuse limits need (docs/plans/17-security.md, D1; Decisions 34 and 35).

In nginx terms, RateLimitProvider is the `limit_req_zone` block of the config: it sets up where the
counts are kept (the zone) and which limits apply, once, for whichever server block uses them. Every
program that counts lists it: the web app in get_providers, the CLI in get_cli_providers and the
public API in get_public_api_providers, so no binding is written twice. The request limits run in
front of the public API with the web app's container (Decision 37); the public API lists these
for its route that issues an API key, which checks a password and so has the login limits
(PublicApiRateLimitProvider; Decisions 61 and 62).

WebRateLimitProvider holds what only the web app can build (Decision 35): RateLimitedLogIn needs the
web app's LogIn, which the CLI's container deliberately doesn't have, and dishka checks every
binding a container lists when the container is built. The request limits' rules live there too.

Delete this file, its lines in get_providers and get_cli_providers, the login and sign-up routes'
requests for RateLimitedLogIn and RateLimitedSignUp, the CLI's RateLimitedCliIdentityProvider line
and the request-limit middleware's line in make_app_with_public_api, and the app is as it was.
"""

from collections.abc import AsyncIterator
from datetime import timedelta

from dishka import Provider, Scope, provide
from redis.asyncio import Redis
from redis.asyncio.retry import Retry
from redis.backoff import NoBackoff
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.base.core.commands.rate_limited_issue_api_key import RateLimitedIssueApiKey
from app.base.core.common.ports.rate_limit_key_hasher import RateLimitKeyHasher
from app.base.core.common.ports.rate_limit_store import RateLimitStore
from app.base.core.common.ports.utc_clock import UtcClock
from app.base.core.common.services.rate_limiter import LoginRateLimits, RateLimiter, RateLimitRule
from app.base.inbound.http.client_ip_bucket import Ipv6PrefixLength
from app.base.inbound.http.request_limits_middleware import RequestRateLimits
from app.base.main.config.settings import PasswordHasherSettings, RateLimitSettings, RedisSettings
from app.base.outbound.adapters.hmac_sha256_rate_limit_key_hasher import HmacSha256RateLimitKeyHasher
from app.base.outbound.adapters.redis_rate_limit_store import RedisRateLimitStore
from app.base.outbound.adapters.sqla_rate_limit_store import SqlaRateLimitStore
from app.base.outbound.adapters.system_utc_timer import SystemUtcTimer
from app.base.outbound.auth_ctx.handlers.rate_limited_log_in import RateLimitedLogIn
from app.base.outbound.auth_ctx.handlers.rate_limited_sign_up import RateLimitedSignUp, SignUpRateLimits


def make_rate_limit_redis_client(settings: RedisSettings, *, timeout_seconds: float) -> Redis:
    """
    The Redis client the Redis store counts with (docs/plans/17-security.md, Step 1k; Decisions 46,
    50 and 51). Building it never connects: the first command does.

    - The server is the shared one (REDIS_HOST, REDIS_PORT, REDIS_PASSWORD), the same Celery
      uses, but the box is the counts' own, REDIS_RATE_LIMIT_DB, so they never mix with Celery's.
    - timeout_seconds (RATE_LIMIT_REDIS_TIMEOUT_SECONDS) caps both connecting and waiting for each
      answer, like nginx's `proxy_connect_timeout` and `proxy_read_timeout`. redis-py's default is
      to wait forever, so a hung Redis would hang every login.
    - One retry, straight away: after Redis restarts, the pool's old connections are dead and the
      first command on one fails at once, so one more try on a fresh connection hides that blip.
      redis-py's default, 3 retries waiting about 1, 2 and 4 seconds, would make every request
      wait seconds during an outage before it fails.
    """
    return Redis(
        host=settings.HOST,
        port=settings.PORT,
        # An empty REDIS_PASSWORD means a Redis with no password (local development).
        password=settings.PASSWORD or None,
        db=settings.RATE_LIMIT_DB,
        socket_connect_timeout=timeout_seconds,
        socket_timeout=timeout_seconds,
        retry=Retry(NoBackoff(), retries=1),
    )


class RateLimitProvider(Provider):
    # Built once when the app starts and shared by every request: none of these hold anything
    # per request. The counts themselves live in the store (Postgres or Redis, RATE_LIMIT_STORE),
    # never in the process's memory, so every app container behind the load balancer sees the
    # same counts.
    scope = Scope.APP

    # The clock (Decision 25): the existing SystemUtcTimer already has UtcClock's shape.
    utc_clock = provide(SystemUtcTimer, provides=UtcClock)

    @provide
    def provide_rate_limit_key_hasher(self, settings: PasswordHasherSettings) -> RateLimitKeyHasher:
        # Decision 26: reuses PasswordHasherSettings.PEPPER, as the API-key hasher does, so no new
        # secret is needed; the hasher derives its own sub-key from it ("rate-limit-v1").
        return HmacSha256RateLimitKeyHasher(pepper=settings.PEPPER.encode())

    @provide
    async def provide_rate_limit_store(
        self,
        settings: RateLimitSettings,
        redis_settings: RedisSettings,
        session_factory: async_sessionmaker[AsyncSession],
    ) -> AsyncIterator[RateLimitStore]:
        # RATE_LIMIT_STORE picks where every limit keeps its counts (Step 1k; Decision 50), for the
        # web app and the CLI alike, since both list this provider.
        if settings.STORE == "postgres":
            # Decision 27: the app's session factory, not the request's session, so each count is
            # committed on its own, at once, whatever happens to the request afterwards. No Redis
            # client is ever created on this path.
            yield SqlaRateLimitStore(session_factory=session_factory)
            return

        # The Redis store: one client, with its own small pool of connections, shared by every
        # request for the life of the program. The code after `yield` runs when the container
        # closes (the app shutting down, or the CLI command ending), as dishka already closes the
        # Postgres engine, so no connection is left open.
        client = make_rate_limit_redis_client(redis_settings, timeout_seconds=settings.REDIS_TIMEOUT_SECONDS)
        try:
            yield RedisRateLimitStore(client=client)
        finally:
            await client.aclose()

    rate_limiter = provide(RateLimiter)

    @provide
    def provide_ipv6_prefix_length(self, settings: RateLimitSettings) -> Ipv6PrefixLength:
        # For the routes' client_ip_bucket calls: how many bits of an IPv6 address are one caller.
        # Here, not in WebRateLimitProvider, since the public API's route that issues a key needs
        # it too (Decision 61); the CLI, which has no IP address, simply never asks for it.
        return Ipv6PrefixLength(settings.IPV6_PREFIX_LENGTH)

    @provide
    def provide_login_rate_limits(self, settings: RateLimitSettings) -> LoginRateLimits:
        # The names keep the two counts apart (RateLimitRule.name). Both use the one login window.
        return LoginRateLimits(
            per_username=RateLimitRule(
                name="login-per-username", limit=settings.LOGIN_PER_USERNAME, window=settings.login_window
            ),
            per_ip=RateLimitRule(name="login-per-ip", limit=settings.LOGIN_PER_IP, window=settings.login_window),
            # RATE_LIMIT_LOGIN_ENABLED (Decision 55).
            enabled=settings.LOGIN_ENABLED,
        )

    @provide
    def provide_sign_up_rate_limits(self, settings: RateLimitSettings) -> SignUpRateLimits:
        # Step 1f. Its own name, so sign-ups and logins from one address are counted apart.
        return SignUpRateLimits(
            per_ip=RateLimitRule(name="signup-per-ip", limit=settings.SIGNUP_PER_IP, window=settings.signup_window),
            # RATE_LIMIT_SIGNUP_ENABLED (Decision 55).
            enabled=settings.SIGNUP_ENABLED,
        )


class WebRateLimitProvider(Provider):
    """The web app's own rate-limit bindings, on top of RateLimitProvider's (Decision 35)."""

    scope = Scope.APP

    @provide
    def provide_request_rate_limits(self, settings: RateLimitSettings) -> RequestRateLimits:
        # Step 1g: the request-limit middleware's rules, a minute and an hour each (Decision 4), per
        # IP address and per API key. Their own names, so these counts never mix with the login's
        # or sign-up's for the same address.
        minute, hour = timedelta(minutes=1), timedelta(hours=1)
        return RequestRateLimits(
            per_ip=(
                RateLimitRule("requests-per-ip-per-minute", settings.REQUESTS_PER_IP_PER_MINUTE, minute),
                RateLimitRule("requests-per-ip-per-hour", settings.REQUESTS_PER_IP_PER_HOUR, hour),
            ),
            per_api_key=(
                RateLimitRule("requests-per-key-per-minute", settings.REQUESTS_PER_KEY_PER_MINUTE, minute),
                RateLimitRule("requests-per-key-per-hour", settings.REQUESTS_PER_KEY_PER_HOUR, hour),
            ),
        )

    # Per request, because the LogIn and SignUp they wrap are per request (each uses the request's
    # session). The CLI has neither: it has no sign-up, and its login is RateLimitedCliIdentityProvider.
    rate_limited_log_in = provide(RateLimitedLogIn, scope=Scope.REQUEST)
    rate_limited_sign_up = provide(RateLimitedSignUp, scope=Scope.REQUEST)


class PublicApiRateLimitProvider(Provider):
    """
    The public API's own rate-limit bindings, on top of RateLimitProvider's (Decisions 61 and 62):
    the route that issues an API key checks a password, so it's limited as a login is. A class of
    its own, as WebRateLimitProvider is, because RateLimitedIssueApiKey needs the public API's
    IssueApiKey, which only that container has.
    """

    # Per request, because the IssueApiKey it wraps is per request (it uses the request's session).
    rate_limited_issue_api_key = provide(RateLimitedIssueApiKey, scope=Scope.REQUEST)
