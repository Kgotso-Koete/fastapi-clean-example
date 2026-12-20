"""
The CLI login's limit per username (docs/plans/17-security.md, Step 1e; Decision 35), wrapped
around CliIdentityProvider, which stays as it was, as RateLimitedLogIn wraps the HTTP login
(Decision 31).

The CLI has no login route: every run checks --username and --password before its command runs.
Someone with a shell on the server could script thousands of runs, one guess each, so the CLI
counts failed logins per username exactly as the HTTP login does, under the same rule
(LoginRateLimits.per_username), so both count into one tally: 10 wrong passwords over HTTP leave
none for the CLI, and the other way round. The CLI runs on the server itself, so it has no IP
address, and the per-IP limit doesn't apply (SEC.D1.AT.J1.A2).

A refusal is RateLimitExceededError, a BaseError, so the CLI's handle_errors prints its fixed
message ("Too many attempts. Please try again later.") and exits with 1. A store that's down raises
StorageError before any password is checked, so the CLI login fails closed as the HTTP one does.
"""

from app.base.core.common.entities.types_ import UserId
from app.base.core.common.ports.identity_provider import IdentityProvider
from app.base.core.common.services.rate_limiter import LoginRateLimits, RateLimiter, RateLimitExceededError
from app.base.main.cli.identity_provider import CliIdentityProvider, CliUsername


class RateLimitedCliIdentityProvider(IdentityProvider):
    """
    CliIdentityProvider with the login limit per username in front.

    1. The attempt is counted against the username typed, before anything else (Decision 23).
    2. Over the limit, it's refused with RateLimitExceededError, and the password is never checked.
    3. Otherwise CliIdentityProvider checks the password as it always has; a wrong one raises its
       own error and the hit stays counted.
    4. A right one clears the username's count (NIST SP 800-63B), as the HTTP login does.
    """

    def __init__(
        self,
        identity_provider: CliIdentityProvider,
        username: CliUsername,
        rate_limiter: RateLimiter,
        limits: LoginRateLimits,
    ) -> None:
        self._identity_provider = identity_provider
        self._username = username
        self._rate_limiter = rate_limiter
        self._limits = limits

    async def get_current_user_id(self) -> UserId:
        # RATE_LIMIT_LOGIN_ENABLED=false (Decision 55): the original password check, nothing counted.
        if not self._limits.enabled:
            return await self._identity_provider.get_current_user_id()

        # Keyed on the username exactly as typed, as the HTTP login keys a username (Decision 32),
        # so the same username lands on the same count from either entrypoint.
        decision = await self._rate_limiter.hit(self._limits.per_username, self._username)
        if not decision.allowed:
            raise RateLimitExceededError(retry_after_seconds=decision.retry_after_seconds)

        # A wrong password or an unknown username raises here, and the hit stays counted.
        user_id = await self._identity_provider.get_current_user_id()

        await self._rate_limiter.clear(self._limits.per_username, self._username)
        return user_id
