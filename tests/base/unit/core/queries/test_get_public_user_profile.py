import pytest

from app.base.core.common.entities.user import User
from app.base.core.common.public_profile_exceptions import PublicProfileNotFoundError
from app.base.core.common.value_objects.description import Description
from app.base.core.common.value_objects.username import Username
from app.base.core.queries.get_public_user_profile import GetPublicUserProfile, GetPublicUserProfileRequest
from app.base.core.queries.models.public_user_profile import PublicUserProfileQm
from app.base.core.queries.ports.public_user_profile_reader import PublicUserProfileReader
from tests.base.unit.core.common.services.factories import create_user, create_username
from tests.base.unit.core.queries.test_own_profile_images import FakeFileLinks, add_picture, expected_image

# GetPublicUserProfile (docs/plans/18-public-profiles.md, Step 12): what anyone, with or without an
# account, may read about a person who made their profile public.
pytestmark = pytest.mark.story("PUB.D2.VI.J1.A1")


class _FakePublicUserProfileReader(PublicUserProfileReader):
    """Holds the public, active accounts by username; any other username is private, deactivated or
    missing, which look alike."""

    def __init__(self, users: list[User]) -> None:
        self._users = {user.username: user for user in users}

    async def get_public_profile(self, username: Username) -> User | None:
        return self._users.get(username)


def _sut(*users: User) -> GetPublicUserProfile:
    return GetPublicUserProfile(
        public_user_profile_reader=_FakePublicUserProfileReader(list(users)),
        file_links=FakeFileLinks(),
    )


@pytest.mark.story("PUB.D3.AT.J1.A2")
async def test_a_public_person_shows_exactly_their_username_description_and_picture() -> None:
    user = create_user(username=create_username("tony-stark"))
    user.description = Description("Genius, billionaire, philanthropist.")
    picture = add_picture(user)

    profile = await _sut(user).execute(GetPublicUserProfileRequest(username="tony-stark"))

    # The whole answer, so a field added later fails this test until it is chosen on purpose
    # (Decision 7): never the id, email address, phone number, role, whether active, or dates.
    assert profile == PublicUserProfileQm(
        username="tony-stark",
        description="Genius, billionaire, philanthropist.",
        images=[expected_image(picture)],
    )


async def test_a_person_with_no_description_or_picture_shows_null_and_an_empty_list() -> None:
    user = create_user(username=create_username("wade-wilson"))

    profile = await _sut(user).execute(GetPublicUserProfileRequest(username="wade-wilson"))

    assert profile == PublicUserProfileQm(username="wade-wilson", description=None, images=[])


@pytest.mark.story("PUB.D3.AT.J1.A1")
async def test_a_private_deactivated_or_missing_person_is_not_found() -> None:
    # The reader gives None for all three (Step 11), so all raise the one error the route answers
    # 404 for, with the organization's message too (Decision 8).
    with pytest.raises(PublicProfileNotFoundError, match=r"^Profile not found\.$"):
        await _sut().execute(GetPublicUserProfileRequest(username="peter-parker"))


@pytest.mark.story("PUB.D3.AT.J1.A1")
@pytest.mark.parametrize("username", ["a", "not a username!", "x" * 300])
async def test_a_username_that_could_never_exist_is_not_found_rather_than_400(username: str) -> None:
    # Telling a visitor "that's not a valid username" would be a different answer from "not found",
    # so it is the same 404, and the reader is never asked.
    with pytest.raises(PublicProfileNotFoundError, match=r"^Profile not found\.$"):
        await _sut().execute(GetPublicUserProfileRequest(username=username))
