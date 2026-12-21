"""
The login limits around IssueApiKey (docs/plans/17-security.md, Decisions 61 and 62), as
RateLimitedLogIn puts them around the HTTP login. IssueApiKey stays as it is.

Issuing an API key (`POST /public/v1/api-keys/`) checks a username or email address and a
password, so it's a login in all but name. Without these limits, only the general request limit
per IP address would slow an attacker guessing one account's password there, far faster than the
login allows. So it counts under the very same rules as the HTTP and CLI logins (LoginRateLimits,
keyed by login_count_key): 10 wrong passwords through any of them leave none for the others.

In nginx terms, the same `limit_req` zone in front of a second location. Delete this file and the
API-key route's request for it, and issuing a key is as it was.
"""

from app.base.core.commands.issue_api_key import IssueApiKey, IssueApiKeyRequest, IssueApiKeyResponse
from app.base.core.common.services.rate_limiter import (
    LoginRateLimits,
    RateLimiter,
    RateLimitExceededError,
    login_count_key,
)


class RateLimitedIssueApiKey:
    """
    IssueApiKey with the login limits in front, in RateLimitedLogIn's four steps:

    1. Every attempt is counted, before anything else, against the username typed and the caller's
       IP address (Decision 23: refused attempts count too).
    2. If either count is over its limit, the attempt is refused with RateLimitExceededError (429)
       and never reaches IssueApiKey: no password is checked, and the refusal looks the same
       whether or not the account exists.
    3. Otherwise IssueApiKey runs as it always has. If it raises (a wrong password, an unknown
       account, or any other refusal), its own error passes through and both hits stay counted.
    4. If a key is issued, the username's count is cleared (NIST SP 800-63B) and the IP address
       gets its one hit back (Decision 30), so both counts hold failures only.
    """

    def __init__(self, issue_api_key: IssueApiKey, rate_limiter: RateLimiter, limits: LoginRateLimits) -> None:
        self._issue_api_key = issue_api_key
        self._rate_limiter = rate_limiter
        self._limits = limits

    async def execute(self, request: IssueApiKeyRequest, *, client_ip: str) -> IssueApiKeyResponse:
        """
        `client_ip` is the caller's IP bucket, worked out by the route from the address the
        trusted-proxy rule settled (client_ip_bucket), as for the HTTP login.
        """
        # RATE_LIMIT_LOGIN_ENABLED=false (Decision 55): the original route, nothing counted.
        if not self._limits.enabled:
            return await self._issue_api_key.execute(request)

        username = login_count_key(request.identifier)

        # Both counts take this attempt, whatever the answer (Decision 23).
        by_username = await self._rate_limiter.hit(self._limits.per_username, username)
        by_ip = await self._rate_limiter.hit(self._limits.per_ip, client_ip)
        if not (by_username.allowed and by_ip.allowed):
            raise RateLimitExceededError(
                retry_after_seconds=max(by_username.retry_after_seconds, by_ip.retry_after_seconds)
            )

        # A refusal raises here, and both hits stay counted.
        issued = await self._issue_api_key.execute(request)

        await self._rate_limiter.clear(self._limits.per_username, username)
        await self._rate_limiter.refund(self._limits.per_ip, client_ip)
        return issued
