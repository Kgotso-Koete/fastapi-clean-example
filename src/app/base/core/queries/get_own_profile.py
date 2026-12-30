import logging

from app.base.core.common.authorization.current_user_service import CurrentUserService
from app.base.core.common.ports.file_links import FileLinks
from app.base.core.queries.models.own_profile import OwnProfileQm, own_profile_from

logger = logging.getLogger(__name__)


class GetOwnProfile:
    """
    - Open to any authenticated caller, via whichever IdentityProvider the
      container has -- cookie session (CoreProvider) or API key
      (PublicApiProvider).
    - Self-service: returns the caller's OWN profile only.
    - No authorize() call -- viewing your own profile needs nothing beyond
      being an authenticated, active user.
    - Bound unmodified into BOTH CoreProvider and PublicApiProvider -- the
      concrete proof that CurrentUserService abstracts over the identity
      mechanism: same class, same logic, two transports.
    """

    def __init__(self, current_user_service: CurrentUserService, file_links: FileLinks) -> None:
        self._current_user_service = current_user_service
        # The images' links (docs/plans/12-file-storage.md, Decision 34): read-only, so the public
        # API can show them without any power over the files.
        self._file_links = file_links

    async def execute(self) -> OwnProfileQm:
        logger.info("Get own profile: started.")

        current_user = await self._current_user_service.get_current_user()

        logger.info("Get own profile: done.")
        # The profile with its images (docs/plans/12-file-storage.md, Decision 33); the description
        # as before, None when the user has none (docs/plans/10-profile-editing.md, decision 4).
        return own_profile_from(current_user, self._file_links)
