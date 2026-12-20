from inspect import getdoc
from typing import Annotated, Any, Final

from dishka import FromDishka
from dishka.integrations.fastapi import inject
from fastapi import APIRouter, Body, Request, status

from app.base.core.common.authorization.exceptions import AuthorizationError
from app.base.core.common.exceptions import BusinessTypeError
from app.base.core.common.services.rate_limiter import RateLimitExceededError
from app.base.core.queries.models.user import UserQm
from app.base.inbound.http.client_ip_bucket import Ipv6PrefixLength, request_client_ip_bucket
from app.base.inbound.http.errors.callbacks import log_info
from app.base.inbound.http.errors.router import make_error_aware_router
from app.base.inbound.http.errors.rules import HTTP_429_TOO_MANY_REQUESTS_RULE, HTTP_503_SERVICE_UNAVAILABLE_RULE
from app.base.outbound.adapters.exceptions import PasswordHasherBusyError
from app.base.outbound.auth_ctx.exceptions import AlreadyAuthenticatedError, AuthenticationError
from app.base.outbound.auth_ctx.handlers.log_in import LogIn, LogInRequest
from app.base.outbound.auth_ctx.handlers.rate_limited_log_in import RateLimitedLogIn
from app.base.outbound.exceptions import StorageError

# Sample request bodies shown in Swagger (/docs); see sign_up.py for why the
# values are chosen by hand. Both log in as the seeded peter-parker
# (scripts/seed_db.py), so they work as-is against a seeded dev stack.
LOG_IN_EXAMPLES: Final[dict[str, Any]] = {
    "by_username": {
        "summary": "Log in with a username",
        "value": {"identifier": "peter-parker", "password": "SpideySense2024!"},
    },
    "by_email": {
        "summary": "Log in with an email address",
        "value": {"identifier": "peter.parker@dailybugle.com", "password": "SpideySense2024!"},
    },
}


def make_log_in_router() -> APIRouter:
    router = make_error_aware_router(on_error=log_info)

    @router.post(
        "/login/",
        error_map={
            StorageError: HTTP_503_SERVICE_UNAVAILABLE_RULE,
            AuthorizationError: status.HTTP_403_FORBIDDEN,
            AlreadyAuthenticatedError: status.HTTP_403_FORBIDDEN,
            BusinessTypeError: status.HTTP_400_BAD_REQUEST,
            AuthenticationError: status.HTTP_401_UNAUTHORIZED,
            PasswordHasherBusyError: HTTP_503_SERVICE_UNAVAILABLE_RULE,
            # The login limits (docs/plans/17-security.md, D1, Step 1d).
            RateLimitExceededError: HTTP_429_TOO_MANY_REQUESTS_RULE,
        },
        status_code=status.HTTP_200_OK,
        description=getdoc(LogIn),
    )
    @inject
    async def log_in(
        request: Annotated[LogInRequest, Body(openapi_examples=LOG_IN_EXAMPLES)],
        http_request: Request,
        handler: FromDishka[RateLimitedLogIn],
        ipv6_prefix_length: FromDishka[Ipv6PrefixLength],
    ) -> UserQm:
        # request.client is the address the trusted-proxy rule settled (Step 0a): the real
        # caller's, or nginx's X-Forwarded-For only when nginx is a trusted proxy. A forged header
        # from anyone else never gets this far. No client at all (some test transports) shares
        # the one "unknown" count (Decision 29).
        client_ip = request_client_ip_bucket(http_request, ipv6_prefix_length=ipv6_prefix_length)
        return await handler.execute(request, client_ip=client_ip)

    return router
