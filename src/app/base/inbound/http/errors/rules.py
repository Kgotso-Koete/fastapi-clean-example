from collections.abc import Mapping
from typing import Final

from fastapi_error_map import Rule, rule, structured
from starlette import status

from app.base.core.common.services.rate_limiter import RateLimitExceededError

SERVICE_UNAVAILABLE_MESSAGE: Final[str] = "Service temporarily unavailable. Please try again later."

HTTP_503_SERVICE_UNAVAILABLE_RULE: Final[Rule] = rule(
    status=status.HTTP_503_SERVICE_UNAVAILABLE,
    translator=structured(server_message=SERVICE_UNAVAILABLE_MESSAGE)(status.HTTP_503_SERVICE_UNAVAILABLE),
)


def _retry_after(err: Exception) -> Mapping[str, str]:
    # Retry-After is the standard HTTP header telling a client how many seconds to wait (nginx's
    # limit_req leaves it out; most API gateways send it). Always the whole window, a fixed value,
    # so a client like `curl --retry` backs off properly and an attacker learns no countdown.
    if isinstance(err, RateLimitExceededError):
        return {"Retry-After": str(err.retry_after_seconds)}
    return {}


# Every abuse limit answers with this one rule (docs/plans/17-security.md, D1): 429 Too Many
# Requests, Retry-After, and RateLimitExceededError's fixed message, so the login, sign-up and
# request limits all look the same from outside.
HTTP_429_TOO_MANY_REQUESTS_RULE: Final[Rule] = rule(
    status=status.HTTP_429_TOO_MANY_REQUESTS,
    headers=_retry_after,
)
