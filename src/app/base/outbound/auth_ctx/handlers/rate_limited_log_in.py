"""
The login limits (docs/plans/17-security.md, Step 1d; Decisions 30, 31 and 32), wrapped around the
original author's LogIn, which stays exactly as it was (AGENTS.md 3.1).

In nginx terms, this is a `limit_req` placed in front of one location: requests are counted and
refused at the door, and only the ones let through reach the code behind it. Delete this file and
the one line in the login route that asks for it, and login is the original again.
"""

# LoginRateLimits and login_count_key live in core, shared by every way in that checks a password
# (Decision 62).
from app.base.core.common.services.rate_limiter import (
    LoginRateLimits,
    RateLimiter,
    RateLimitExceededError,
    login_count_key,
)
from app.base.core.queries.models.user import UserQm
from app.base.outbound.auth_ctx.handlers.log_in import LogIn, LogInRequest


class RateLimitedLogIn:
    """
    LogIn with the login limits in front (Decision 31).

    1. Every attempt is counted, before anything else, against the username typed and the
       caller's IP address (Decision 23: refused attempts count too).
    2. If either count is over its limit, the attempt is refused with RateLimitExceededError
       (429) and never reaches LogIn: no password is checked, so a refused guess costs no bcrypt
       and can't confirm a right password, and the refusal looks the same whether or not the
       username exists (nothing has been looked up yet).
    3. Otherwise LogIn runs as it always has. If it fails (a wrong password, an unknown
       username), its own error passes through and both hits stay counted.
    4. If it succeeds, the username's count is cleared (NIST SP 800-63B: a successful login
       disregards earlier failures) and the IP address gets its one hit back (Decision 30), so
       both counts hold failed logins only.
    """

    def __init__(self, log_in: LogIn, rate_limiter: RateLimiter, limits: LoginRateLimits) -> None:
        self._log_in = log_in
        self._rate_limiter = rate_limiter
        self._limits = limits

    async def execute(self, request: LogInRequest, *, client_ip: str) -> UserQm:
        """
        `client_ip` is the caller's IP bucket, worked out by the HTTP route from the address
        Step 0a's trusted-proxy rule settled (client_ip_bucket), so a forged X-Forwarded-For
        header never reaches here.
        """
        # Switched off (Decision 55): the original login, as if this wrapper weren't there.
        if not self._limits.enabled:
            return await self._log_in.execute(request)

        username = login_count_key(request.identifier)

        # Both counts take this attempt, whatever the answer (Decision 23).
        by_username = await self._rate_limiter.hit(self._limits.per_username, username)
        by_ip = await self._rate_limiter.hit(self._limits.per_ip, client_ip)
        if not (by_username.allowed and by_ip.allowed):
            # Both windows are the login window today; the longer of the two is the honest wait
            # should they ever differ.
            raise RateLimitExceededError(
                retry_after_seconds=max(by_username.retry_after_seconds, by_ip.retry_after_seconds)
            )

        # A failure raises here, and both hits stay counted.
        user = await self._log_in.execute(request)

        await self._rate_limiter.clear(self._limits.per_username, username)
        await self._rate_limiter.refund(self._limits.per_ip, client_ip)
        return user
