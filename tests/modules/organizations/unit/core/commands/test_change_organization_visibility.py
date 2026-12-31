from datetime import timedelta

import pytest

from app.base.core.common.authorization.exceptions import AuthorizationError
from app.base.core.common.entities.types_ import UserId
from app.base.core.common.value_objects.description import Description
from app.base.core.common.value_objects.utc_datetime import UtcDatetime
from app.base.core.common.value_objects.visibility import Visibility
from app.modules.organizations.core.commands.change_organization_visibility import (
    ChangeOrganizationVisibility,
    ChangeOrganizationVisibilityRequest,
)
from app.modules.organizations.core.commands.ports.organization_repository import OrganizationRepository
from app.modules.organizations.core.common.authorization.organization_exceptions import OrganizationNotFoundError
from app.modules.organizations.core.common.entities.organization import Organization, OrganizationId
from app.modules.organizations.core.common.entities.organization_membership import (
    OrganizationMembership,
    OrganizationMembershipId,
    OrganizationRole,
)
from app.modules.organizations.core.common.factories.organization_id_factory import create_organization_id
from app.modules.organizations.core.common.value_objects.organization_name import OrganizationName
from tests.base.unit.core.commands.api_keys.factories import FakeTransactionManager
from tests.base.unit.core.common.services.factories import create_user
from tests.modules.organizations.unit.core.commands.factories import NOW, create_current_organization_service

# ChangeOrganizationVisibility (docs/plans/18-public-profiles.md, Step 2; Decisions 5 and 6): an
# Owner or Admin makes the organization's profile public, or private again. A Member gets 403 and a
# non-member 404, from CurrentOrganizationService, as for every other change to an organization.
pytestmark = [pytest.mark.story("PUB.D1.OM.J1.A1"), pytest.mark.story("PUB.D1.OM.J1.A2")]


class _FakeOrganizationRepository(OrganizationRepository):
    """Holds organizations by id; ChangeOrganizationVisibility only reads one, so every other
    method raises NotImplementedError (the same fake test_update_organization.py keeps)."""

    def __init__(self, organizations: list[Organization]) -> None:
        self.organizations = {o.id_: o for o in organizations}

    def add(self, organization: Organization) -> None:
        raise NotImplementedError

    async def get_by_id(self, organization_id: OrganizationId, *, for_update: bool = False) -> Organization | None:
        return self.organizations.get(organization_id)

    async def delete(self, organization: Organization) -> None:
        raise NotImplementedError

    def add_membership(self, membership: OrganizationMembership) -> None:
        raise NotImplementedError

    async def get_membership_by_id(
        self,
        organization_id: OrganizationId,
        membership_id: OrganizationMembershipId,
    ) -> OrganizationMembership | None:
        raise NotImplementedError

    async def get_membership_for_user(
        self,
        organization_id: OrganizationId,
        user_id: UserId,
    ) -> OrganizationMembership | None:
        raise NotImplementedError

    async def delete_membership(self, membership: OrganizationMembership) -> None:
        raise NotImplementedError

    async def count_owners(self, organization_id: OrganizationId) -> int:
        raise NotImplementedError


class _Harness:
    """One private "Avengers" organization and a caller holding `caller_role` in it (None = not a
    member). `organization_exists=False` simulates the row vanishing after the role check passed."""

    def __init__(self, *, caller_role: OrganizationRole | None, organization_exists: bool = True) -> None:
        caller = create_user()
        self.organization = Organization(
            id_=create_organization_id(),
            name=OrganizationName("Avengers"),
            description=Description("Earth's mightiest heroes."),
            created_by_user_id=caller.id_,
            created_at=UtcDatetime(NOW - timedelta(days=30)),
        )
        self.transaction_manager = FakeTransactionManager()
        self.sut = ChangeOrganizationVisibility(
            current_organization_service=create_current_organization_service(caller, caller_role),
            organization_repository=_FakeOrganizationRepository([self.organization] if organization_exists else []),
            transaction_manager=self.transaction_manager,
        )

    def request(self, visibility: Visibility) -> ChangeOrganizationVisibilityRequest:
        return ChangeOrganizationVisibilityRequest(organization_id=self.organization.id_, visibility=visibility)


@pytest.mark.parametrize(
    "caller_role",
    [
        pytest.param(OrganizationRole.ADMIN, id="admin"),
        pytest.param(OrganizationRole.OWNER, id="owner"),
    ],
)
async def test_an_admin_or_owner_makes_it_public(caller_role: OrganizationRole) -> None:
    h = _Harness(caller_role=caller_role)

    response = await h.sut.execute(h.request(Visibility.PUBLIC))

    # The answer is the organization's id and the value now in force, nothing else.
    assert response == {"id": h.organization.id_, "visibility": Visibility.PUBLIC}
    assert h.organization.visibility is Visibility.PUBLIC
    assert h.transaction_manager.commit_call_count == 1


@pytest.mark.parametrize(
    "caller_role",
    [
        pytest.param(OrganizationRole.ADMIN, id="admin"),
        pytest.param(OrganizationRole.OWNER, id="owner"),
    ],
)
async def test_an_admin_or_owner_makes_a_public_one_private_again(caller_role: OrganizationRole) -> None:
    h = _Harness(caller_role=caller_role)
    h.organization.visibility = Visibility.PUBLIC

    response = await h.sut.execute(h.request(Visibility.PRIVATE))

    assert response == {"id": h.organization.id_, "visibility": Visibility.PRIVATE}
    assert h.organization.visibility == Visibility.PRIVATE
    assert h.transaction_manager.commit_call_count == 1


async def test_setting_the_value_it_already_has_is_accepted() -> None:
    # A PUT says what the value should be, so repeating it changes nothing and is no error.
    h = _Harness(caller_role=OrganizationRole.ADMIN)

    response = await h.sut.execute(h.request(Visibility.PRIVATE))

    assert response == {"id": h.organization.id_, "visibility": Visibility.PRIVATE}
    assert h.organization.visibility is Visibility.PRIVATE


@pytest.mark.story("PUB.D3.AT.J1.A3")
async def test_a_member_is_refused_and_nothing_changes() -> None:
    h = _Harness(caller_role=OrganizationRole.MEMBER)

    with pytest.raises(AuthorizationError):
        await h.sut.execute(h.request(Visibility.PUBLIC))

    assert h.organization.visibility is Visibility.PRIVATE
    assert h.transaction_manager.commit_call_count == 0


@pytest.mark.story("PUB.D3.AT.J1.A3")
async def test_a_non_member_is_told_it_does_not_exist_and_nothing_changes() -> None:
    # 404, never 403, so an outsider can't confirm the organization exists (ORG.D1.US.J2.A1).
    h = _Harness(caller_role=None)

    with pytest.raises(OrganizationNotFoundError):
        await h.sut.execute(h.request(Visibility.PUBLIC))

    assert h.organization.visibility is Visibility.PRIVATE
    assert h.transaction_manager.commit_call_count == 0


async def test_an_organization_deleted_after_the_role_check_is_not_found() -> None:
    # The role check proved it existed; a concurrent delete still answers 404, never a crash.
    h = _Harness(caller_role=OrganizationRole.ADMIN, organization_exists=False)

    with pytest.raises(OrganizationNotFoundError):
        await h.sut.execute(h.request(Visibility.PUBLIC))

    assert h.transaction_manager.commit_call_count == 0
