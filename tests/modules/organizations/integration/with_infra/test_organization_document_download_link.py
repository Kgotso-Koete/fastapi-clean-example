"""
An organization document's download on S3 or R2 (docs/plans/12-file-storage.md, Step 11; Decision
16): the route checks the caller's membership, as on disk, then redirects (307) to the short-lived
link the storage gives. LinkFileStorage stands in for the S3 adapter.
"""

from collections.abc import Sequence

import httpx2
import pytest
from dishka import Provider
from sqlalchemy.ext.asyncio import AsyncSession

from app.base.core.common.services.user import UserService
from app.modules.organizations.core.common.entities.organization_membership import OrganizationRole
from tests.base.integration.with_infra.link_file_storage import (
    LinkFileStorage,
    link_file_storage_overrides,
    link_for,
)
from tests.modules.organizations.integration.with_infra.constants import ORGANIZATIONS_ENDPOINT
from tests.modules.organizations.integration.with_infra.helpers import (
    add_membership,
    create_organization_as,
    log_in,
    new_account,
)


@pytest.fixture
def it_link_storage() -> LinkFileStorage:
    return LinkFileStorage()


@pytest.fixture
def it_di_overrides(it_link_storage: LinkFileStorage) -> Sequence[Provider]:
    return link_file_storage_overrides(it_link_storage)


@pytest.mark.story("FIL.D4.OM.J2.A2")
@pytest.mark.story("FIL.D5.AT.J2.A1")
async def test_a_member_is_redirected_to_the_link_and_an_outsider_gets_404(
    it_client: httpx2.AsyncClient,
    it_session: AsyncSession,
    it_user_service: UserService,
    it_link_storage: LinkFileStorage,
) -> None:
    owner = await new_account(it_session, it_user_service)
    member = await new_account(it_session, it_user_service)
    outsider = await new_account(it_session, it_user_service)
    organization_id = await create_organization_as(it_client, owner)
    await add_membership(it_session, organization_id, member, OrganizationRole.MEMBER)
    uploaded = await it_client.post(
        f"{ORGANIZATIONS_ENDPOINT}{organization_id}/documents/",
        files={"file": ("charter.pdf", b"%PDF-1.7\n the charter", "application/pdf")},
    )
    assert uploaded.status_code == 201, uploaded.text
    [key] = it_link_storage.files

    await log_in(it_client, member)
    as_member = await it_client.get(uploaded.json()["download_url"])
    await log_in(it_client, outsider)
    as_outsider = await it_client.get(uploaded.json()["download_url"])

    assert as_member.status_code == 307, as_member.text
    assert as_member.headers["location"] == link_for(key)
    # Membership is checked before any link is made (Decision 16).
    assert as_outsider.status_code == 404
    assert "location" not in as_outsider.headers
