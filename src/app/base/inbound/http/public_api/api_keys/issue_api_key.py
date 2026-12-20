from inspect import getdoc
from typing import Annotated, Any, Final

from dishka import FromDishka
from dishka.integrations.fastapi import inject
from fastapi import APIRouter, Body, Request, status

from app.base.core.commands.api_key_exceptions import ApiKeyLimitExceededError, InvalidApiKeyCredentialsError
from app.base.core.commands.issue_api_key import IssueApiKey, IssueApiKeyRequest, IssueApiKeyResponse
from app.base.core.commands.rate_limited_issue_api_key import RateLimitedIssueApiKey
from app.base.core.common.exceptions import BusinessTypeError
from app.base.core.common.services.rate_limiter import RateLimitExceededError
from app.base.inbound.http.client_ip_bucket import Ipv6PrefixLength, request_client_ip_bucket
from app.base.inbound.http.errors.callbacks import log_info
from app.base.inbound.http.errors.router import make_error_aware_router
from app.base.inbound.http.errors.rules import HTTP_429_TOO_MANY_REQUESTS_RULE, HTTP_503_SERVICE_UNAVAILABLE_RULE
from app.base.outbound.exceptions import StorageError

# Sample request body shown in Swagger (/docs), which developers copy. The
# schema only says "string" and "integer", so the values are chosen by hand to
# pass core's rules (expires_in_days 1-365); the credentials are the seeded
# peter-parker's (scripts/seed_db.py), and tests/base/sanity/inbound/http/ checks
# the fields against the schema (docs/plans/15-upstream-autumn-2026.md,
# Step 5, item 10).
ISSUE_API_KEY_EXAMPLES: Final[dict[str, Any]] = {
    "thirty_day_key": {
        "summary": "Issue a key that expires in 30 days",
        "value": {
            "identifier": "peter-parker",
            "password": "SpideySense2024!",
            "expires_in_days": 30,
            "label": "Spider-Sense Dev Key",
        },
    },
}


def make_issue_api_key_router() -> APIRouter:
    router = make_error_aware_router(on_error=log_info)

    @router.post(
        "/",
        # No auth dependency on this route, unlike list/revoke -- this is
        # the "open, prove who you are via the request body" route, exactly
        # like POST /account/login/. See the plan's router-group note.
        error_map={
            StorageError: HTTP_503_SERVICE_UNAVAILABLE_RULE,
            BusinessTypeError: status.HTTP_400_BAD_REQUEST,
            InvalidApiKeyCredentialsError: status.HTTP_401_UNAUTHORIZED,
            ApiKeyLimitExceededError: status.HTTP_409_CONFLICT,
            # The login limits (docs/plans/17-security.md, Decisions 61 and 62): this route checks
            # a password, so it's limited as the login is, with the login's 429.
            RateLimitExceededError: HTTP_429_TOO_MANY_REQUESTS_RULE,
        },
        status_code=status.HTTP_201_CREATED,
        description=getdoc(IssueApiKey),
    )
    @inject
    async def issue_api_key(
        request: Annotated[IssueApiKeyRequest, Body(openapi_examples=ISSUE_API_KEY_EXAMPLES)],
        http_request: Request,
        handler: FromDishka[RateLimitedIssueApiKey],
        ipv6_prefix_length: FromDishka[Ipv6PrefixLength],
    ) -> IssueApiKeyResponse:
        # The caller's IP bucket, as the login route works it out: from the address the
        # trusted-proxy rule settled (Step 0a), so a forged X-Forwarded-For never gets this far.
        client_ip = request_client_ip_bucket(http_request, ipv6_prefix_length=ipv6_prefix_length)
        return await handler.execute(request, client_ip=client_ip)

    return router
