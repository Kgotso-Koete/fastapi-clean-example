import logging
from dataclasses import dataclass

from app.base.core.common.exceptions import BusinessTypeError
from app.base.core.common.ports.file_links import FileLinks
from app.base.core.common.public_profile_exceptions import PublicProfileNotFoundError
from app.base.core.common.value_objects.username import Username
from app.base.core.queries.models.own_profile import user_images_shown
from app.base.core.queries.models.public_user_profile import PublicUserProfileQm
from app.base.core.queries.ports.public_user_profile_reader import PublicUserProfileReader

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True, kw_only=True)
class GetPublicUserProfileRequest:
    # As typed in the address, not yet checked: the use case checks it, so an invalid one can
    # answer exactly as a missing one does.
    username: str


class GetPublicUserProfile:
    """
    - A person's public profile (docs/plans/18-public-profiles.md, Step 12; PUB.D2.VI.J1.A1): their
      username, description and picture, the picture with its link.
    - Open to anyone, with or without an account: no CurrentUserService, so it never asks who is
      calling.
    - A private account, a deactivated one, a username nobody has, and one nobody could have are
      all "Profile not found." (404), so nobody can tell them apart (PUB.D3.AT.J1.A1).
    """

    def __init__(self, public_user_profile_reader: PublicUserProfileReader, file_links: FileLinks) -> None:
        self._public_user_profile_reader = public_user_profile_reader
        # The picture's link only (plan 12, Decision 34): read-only.
        self._file_links = file_links

    async def execute(self, request: GetPublicUserProfileRequest) -> PublicUserProfileQm:
        logger.info("Get public user profile: started.")
        try:
            username = Username(request.username)
        except BusinessTypeError:
            # A username no account could have: the same answer as one nobody has, never a 400
            # that would tell the two apart.
            logger.info("Get public user profile: none here.")
            raise PublicProfileNotFoundError from None
        user = await self._public_user_profile_reader.get_public_profile(username)
        if user is None:
            logger.info("Get public user profile: none here.")
            raise PublicProfileNotFoundError
        logger.info("Get public user profile: done.")
        return PublicUserProfileQm(
            username=user.username.value,
            description=user.description.value if user.description is not None else None,
            images=user_images_shown(user, self._file_links),
        )
