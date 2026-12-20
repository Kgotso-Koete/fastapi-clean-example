"""
The sign-up limit (docs/plans/17-security.md, Step 1f; Decision 36), wrapped around the original
author's SignUp, which stays exactly as it was (AGENTS.md 3.1), as RateLimitedLogIn wraps LogIn
(Decision 31).

In nginx terms, this is a `limit_req` placed in front of the sign-up location: requests are
counted and refused at the door, and only the ones let through reach the code behind it. Delete
this file and the one line in the sign-up route that asks for it, and sign-up is the original again.
"""

from dataclasses import dataclass

from app.base.core.common.services.rate_limiter import RateLimiter, RateLimitExceededError, RateLimitRule
from app.base.core.queries.models.user import UserQm
from app.base.outbound.auth_ctx.handlers.sign_up import SignUp, SignUpRequest


@dataclass(frozen=True, slots=True)
class SignUpRateLimits:
    """
    The sign-up limit, built from RateLimitSettings when the app starts: sign-up attempts per IP
    address (SEC.D1.AT.J1.A3). A class of its own, like LoginRateLimits, so the container can tell
    it apart from every other rule.
    """

    per_ip: RateLimitRule
    # RATE_LIMIT_SIGNUP_ENABLED (docs/plans/17-security.md, Decision 55). Off, every sign-up goes
    # straight to the original code and nothing is counted.
    enabled: bool = True


class RateLimitedSignUp:
    """
    SignUp with the sign-up limit in front.

    1. Every attempt is counted against the caller's IP address, before anything else (Decision
       23). That includes attempts SignUp then turns down, such as "username taken", because that
       answer still told the caller the username exists (SEC.D3.T5).
    2. If the count is over its limit, the attempt is refused with RateLimitExceededError (429) and
       never reaches SignUp: no password is hashed and no row is written.
    3. Otherwise SignUp runs as it always has, and its own answer or error passes through.
    4. Nothing is ever given back, unlike a successful login (Decision 30): a script creating
       accounts succeeds every time, so only counting every attempt can stop it.

    If the store holding the counts is down, its StorageError passes through before SignUp runs,
    and the sign-up route answers 503: sign-up fails closed, as login does (Decision 36).
    """

    def __init__(self, sign_up: SignUp, rate_limiter: RateLimiter, limits: SignUpRateLimits) -> None:
        self._sign_up = sign_up
        self._rate_limiter = rate_limiter
        self._limits = limits

    async def execute(self, request: SignUpRequest, *, client_ip: str) -> UserQm:
        """
        `client_ip` is the caller's IP bucket, worked out by the HTTP route from the address
        Step 0a's trusted-proxy rule settled (client_ip_bucket), so a forged X-Forwarded-For
        header never reaches here.
        """
        # Switched off (Decision 55): the original sign-up, as if this wrapper weren't there.
        if not self._limits.enabled:
            return await self._sign_up.execute(request)

        decision = await self._rate_limiter.hit(self._limits.per_ip, client_ip)
        if not decision.allowed:
            raise RateLimitExceededError(retry_after_seconds=decision.retry_after_seconds)

        return await self._sign_up.execute(request)
