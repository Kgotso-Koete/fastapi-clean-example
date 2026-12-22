from inspect import getdoc
from typing import Annotated

from dishka import FromDishka
from dishka.integrations.fastapi import inject
from fastapi import APIRouter, Depends, Query
from starlette import status

from app.base.core.common.authorization.exceptions import AuthorizationError
from app.base.core.common.exceptions import BusinessTypeError
from app.base.core.common.value_objects.search_query import SearchQuery
from app.base.core.queries.query_support.exceptions import PaginationError
from app.base.core.queries.query_support.offset_pagination import OffsetPaginationParams
from app.base.inbound.http.errors.callbacks import log_info
from app.base.inbound.http.errors.router import make_error_aware_router
from app.base.inbound.http.errors.rules import HTTP_503_SERVICE_UNAVAILABLE_RULE
from app.base.inbound.http.search_pagination import search_pagination
from app.base.outbound.auth_ctx.exceptions import AuthenticationError
from app.base.outbound.exceptions import ReaderError, StorageError
from app.modules.organizations.core.queries.ports.organization_reader import ListMyOrganizationsQm
from app.modules.organizations.core.queries.search_my_organizations import (
    SearchMyOrganizations,
    SearchMyOrganizationsRequest,
)


def make_search_my_organizations_router() -> APIRouter:
    """
    GET /api/v1/organizations/search/ (docs/plans/11-search.md, Step 6; SCH.D3.OM.J1.A1 and A2):
    the caller's own organizations, searched, beside the list it narrows. A GET, so no CSRF token.
    No GET route under /organizations/ takes an id as its only part, so `search` can't be
    mistaken for one.
    """
    router = make_error_aware_router(on_error=log_info)

    @router.get(
        "/search/",
        error_map={
            AuthenticationError: status.HTTP_401_UNAUTHORIZED,
            # An unknown/inactive caller (CurrentUserService), as for ListMyOrganizations.
            AuthorizationError: status.HTTP_403_FORBIDDEN,
            # Text that breaks the search box's rules (SearchQuery).
            BusinessTypeError: status.HTTP_400_BAD_REQUEST,
            PaginationError: status.HTTP_400_BAD_REQUEST,
            StorageError: HTTP_503_SERVICE_UNAVAILABLE_RULE,
            ReaderError: HTTP_503_SERVICE_UNAVAILABLE_RULE,
        },
        status_code=status.HTTP_200_OK,
        description=getdoc(SearchMyOrganizations),
    )
    @inject
    async def search_my_organizations(
        # Required: no `q` is a malformed request (422); its rules are SearchQuery's (400).
        q: Annotated[str, Query(description=f"{SearchQuery.MIN_LEN} to {SearchQuery.MAX_LEN} characters.")],
        page: Annotated[OffsetPaginationParams, Depends(search_pagination)],
        interactor: FromDishka[SearchMyOrganizations],
    ) -> ListMyOrganizationsQm:
        request = SearchMyOrganizationsRequest(text=q, limit=page.limit, offset=page.offset)
        return await interactor.execute(request)

    return router
