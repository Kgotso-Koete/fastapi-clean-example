import logging

from app.base.core.commands.ports.expired_data_purger import ExpiredDataPurger, PurgeCounts
from app.base.core.commands.ports.transaction_manager import TransactionManager
from app.base.core.commands.ports.utc_timer import UtcTimer
from app.base.core.common.authorization.current_user_service import CurrentUserService

logger = logging.getLogger(__name__)


class PurgeExpiredData:
    """
    - Run by the `retention purge` CLI command, on a schedule (cron).
    - Deletes login sessions that have ended and rate-limit counts whose
      window is over, so neither table grows for ever (POPIA s14).
    """

    # docs/plans/17-security.md, Step 5f (shrunk by Decision 69): the rest of the retention schedule
    # (expired invitations, sent emails, deactivated accounts) waits for the stories it serves. No
    # role check: whoever can run the CLI already has a shell on the server, and only rows whose
    # time is up are deleted.

    def __init__(
        self,
        current_user_service: CurrentUserService,
        expired_data_purger: ExpiredDataPurger,
        utc_timer: UtcTimer,
        transaction_manager: TransactionManager,
    ) -> None:
        self._current_user_service = current_user_service
        self._expired_data_purger = expired_data_purger
        self._utc_timer = utc_timer
        self._transaction_manager = transaction_manager

    async def execute(self) -> PurgeCounts:
        logger.info("Purge expired data: started.")
        # Any active account may run it; asking for the caller is what makes the CLI check the login
        # at all, so wrong credentials are refused like every other command's.
        await self._current_user_service.get_current_user()
        counts = await self._expired_data_purger.purge(now=self._utc_timer.now)
        await self._transaction_manager.commit()
        logger.info(
            "Purge expired data: done, %d sessions and %d rate-limit counts deleted.",
            counts.sessions,
            counts.rate_limit_counts,
        )
        return counts
