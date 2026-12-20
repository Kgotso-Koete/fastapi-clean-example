import logging
from collections.abc import AsyncIterator

from app.base.core.common.authorization.current_user_service import CurrentUserService
from app.modules.organizations.core.common.membership_export import ExportRow, membership_export_pages
from app.modules.organizations.core.common.ports.membership_export_reader import MembershipExportReader

logger = logging.getLogger(__name__)


class ExportMyMemberships:
    """
    - Open to any authenticated caller.
    - Exports every membership row of the caller's, accepted, pending or
      expired, across every organization, as CSV (POPIA s23: a person may
      ask what data is held about them).
    - User-scoped, NOT organization-scoped, like ListMyInvitations.
    """

    def __init__(
        self,
        current_user_service: CurrentUserService,
        membership_export_reader: MembershipExportReader,
    ) -> None:
        self._current_user_service = current_user_service
        self._membership_export_reader = membership_export_reader

    async def execute(self) -> AsyncIterator[list[ExportRow]]:
        """
        Checks the caller now, then hands back the pages to read. The check
        comes first so an unknown caller is refused before a download starts:
        once a streamed response has begun, its status can no longer change.
        The pages and their columns are membership_export_pages's
        (docs/plans/17-security.md, Steps 5b-2 and 5b-5), shared with the
        emailed export.
        """
        logger.info("Export my memberships: started.")
        current_user = await self._current_user_service.get_current_user()
        # Who took a copy of their data, and when (SEC.D5.US.J1.A1; Decision 78): the id, never
        # the email address, which the log needn't hold.
        logger.info("Export my memberships: downloading for user %s.", current_user.id_)
        return membership_export_pages(self._membership_export_reader, current_user.id_)
