from uuid import uuid4

import pytest

from app.base.core.common.public_profile_exceptions import PublicProfileNotFoundError
from app.modules.organizations.core.common.entities.organization import OrganizationId
from app.modules.organizations.core.queries.get_public_organization_profile import (
    GetPublicOrganizationProfile,
    GetPublicOrganizationProfileRequest,
)
from app.modules.organizations.core.queries.ports.public_organization_profile_reader import (
    PublicOrganizationProfileReader,
    StoredPublicOrganizationQm,
)
from tests.modules.organizations.unit.core.queries.organization_factories import (
    FakeFileLinks,
    shown_image,
    stored_image,
)

# GetPublicOrganizationProfile (docs/plans/18-public-profiles.md, Step 6): what anyone, with or
# without an account, may read about an organization its Owner or Admin made public.
pytestmark = pytest.mark.story("PUB.D1.VI.J1.A1")


class _FakePublicOrganizationProfileReader(PublicOrganizationProfileReader):
    """Holds the public organizations by id; any other id is private or missing, which look alike."""

    def __init__(self, organizations: list[StoredPublicOrganizationQm]) -> None:
        self._organizations = {o["id"]: o for o in organizations}

    async def get_public_profile(self, organization_id: OrganizationId) -> StoredPublicOrganizationQm | None:
        return self._organizations.get(organization_id)


def _sut(*organizations: StoredPublicOrganizationQm) -> GetPublicOrganizationProfile:
    return GetPublicOrganizationProfile(
        public_organization_profile_reader=_FakePublicOrganizationProfileReader(list(organizations)),
        file_links=FakeFileLinks(),
    )


@pytest.mark.story("PUB.D3.AT.J1.A2")
async def test_a_public_organization_shows_exactly_its_four_fields_with_image_links_in_order() -> None:
    organization_id = uuid4()
    logo = stored_image(organization_id, "blue", 0)
    tower = stored_image(organization_id, "green", 1)
    sut = _sut(
        StoredPublicOrganizationQm(
            id=organization_id, name="Avengers", description="Earth's mightiest heroes.", images=[logo, tower]
        )
    )

    profile = await sut.execute(GetPublicOrganizationProfileRequest(organization_id=organization_id))

    # The whole answer, so a field added later fails this test until it is chosen on purpose
    # (Decision 7): each image's storage key becomes its link, and the key itself is never sent.
    assert profile == {
        "id": organization_id,
        "name": "Avengers",
        "description": "Earth's mightiest heroes.",
        "images": [shown_image(logo), shown_image(tower)],
    }


@pytest.mark.story("PUB.D3.AT.J1.A1")
async def test_a_private_or_missing_organization_is_not_found() -> None:
    # The reader gives None for both (Step 5), so both raise the one error the route answers 404
    # for, with one message (Decision 8).
    sut = _sut()

    with pytest.raises(PublicProfileNotFoundError, match=r"^Profile not found\.$"):
        await sut.execute(GetPublicOrganizationProfileRequest(organization_id=uuid4()))
