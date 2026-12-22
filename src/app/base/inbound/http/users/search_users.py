from inspect import getdoc
from typing import Annotated

from dishka import FromDishka
from dishka.integrations.fastapi import inject
from fastapi import APIRouter, Depends, Query
from starlette import status

from app.base.core.common.authorization.exceptions import AuthorizationError
from app.base.core.common.exceptions import BusinessTypeError
from app.base.core.common.value_objects.search_query import SearchQuery
from app.base.core.queries.ports.user_reader import ListUsersQm
from app.base.core.queries.query_support.exceptions import PaginationError
from app.base.core.queries.query_support.offset_pagination import OffsetPaginationParams
from app.base.core.queries.search_users import SearchUsers, SearchUsersRequest
from app.base.inbound.http.errors.callbacks import log_info
from app.base.inbound.http.errors.router import make_error_aware_router
from app.base.inbound.http.errors.rules import HTTP_503_SERVICE_UNAVAILABLE_RULE
from app.base.inbound.http.search_pagination import search_pagination
from app.base.outbound.auth_ctx.exceptions import AuthenticationError
from app.base.outbound.exceptions import ReaderError, StorageError


def make_search_users_router() -> APIRouter:
    """
    GET /api/v1/users/search/ (docs/plans/11-search.md, Step 4; SCH.D2.AD.J1.A1): account search,
    beside the users list it narrows. A GET, so no CSRF token; `search` can't be mistaken for an id,
    since no GET route under /users/ takes one in that place.
    """
    router = make_error_aware_router(on_error=log_info)

    @router.get(
        "/search/",
        error_map={
            AuthenticationError: status.HTTP_401_UNAUTHORIZED,
            StorageError: HTTP_503_SERVICE_UNAVAILABLE_RULE,
            AuthorizationError: status.HTTP_403_FORBIDDEN,
            # Text that breaks the search box's rules (SearchQuery): too short, too long, too many
            # words, or no word of two letters or more.
            BusinessTypeError: status.HTTP_400_BAD_REQUEST,
            PaginationError: status.HTTP_400_BAD_REQUEST,
            ReaderError: HTTP_503_SERVICE_UNAVAILABLE_RULE,
        },
        status_code=status.HTTP_200_OK,
        description=getdoc(SearchUsers),
    )
    @inject
    async def search_users(
        # Required: no `q` at all is a malformed request, which FastAPI answers 422 before any of
        # our code runs. Its length is checked by SearchQuery (400), not here, so the rule lives in
        # one place.
        q: Annotated[str, Query(description=f"{SearchQuery.MIN_LEN} to {SearchQuery.MAX_LEN} characters.")],
        page: Annotated[OffsetPaginationParams, Depends(search_pagination)],
        interactor: FromDishka[SearchUsers],
    ) -> ListUsersQm:
        request = SearchUsersRequest(text=q, limit=page.limit, offset=page.offset)
        return await interactor.execute(request)

    return router
