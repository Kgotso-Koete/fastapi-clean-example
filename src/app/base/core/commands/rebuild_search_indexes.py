import logging

from app.base.core.commands.ports.search_index_rebuilder import RebuiltIndex, SearchIndexRebuilders
from app.base.core.common.authorization.authorize import authorize
from app.base.core.common.authorization.current_user_service import CurrentUserService
from app.base.core.common.authorization.permissions import CanManageRole, RoleManagementContext
from app.base.core.common.entities.types_ import UserRole

logger = logging.getLogger(__name__)


class RebuildSearchIndexes:
    """
    - Run by the `search reindex` CLI command (docs/plans/11-search.md, Step 12; Decision 20;
      SCH.D4.OP.J1.A2): to set Elasticsearch up for the first time, or to repair an index that
      has drifted.
    - Admins only: a rebuild copies every account's username and email, so the login must be one
      that may manage accounts, as for account search.
    - Rebuilds every index from Postgres, base's first, then each unit's, and reports what each
      wrote. Searches keep answering throughout: each rebuild fills a new index before moving the
      alias onto it.
    """

    def __init__(
        self,
        current_user_service: CurrentUserService,
        rebuilders: SearchIndexRebuilders,
    ) -> None:
        self._current_user_service = current_user_service
        self._rebuilders = rebuilders

    async def execute(self) -> list[RebuiltIndex]:
        logger.info("Rebuild search indexes: started.")
        current_user = await self._current_user_service.get_current_user()
        authorize(
            CanManageRole(),
            context=RoleManagementContext(subject=current_user, target_role=UserRole.USER),
        )

        rebuilt: list[RebuiltIndex] = []
        for rebuilder in self._rebuilders:
            result = await rebuilder.rebuild()
            logger.info("Rebuild search indexes: %s now holds %d documents.", result.index, result.documents)
            rebuilt.append(result)

        logger.info("Rebuild search indexes: done, %d indexes.", len(rebuilt))
        return rebuilt
