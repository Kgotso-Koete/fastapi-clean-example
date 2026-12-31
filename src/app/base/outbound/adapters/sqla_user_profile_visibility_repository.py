from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.base.core.commands.ports.user_profile_visibility_repository import UserProfileVisibilityRepository
from app.base.core.common.entities.types_ import UserId
from app.base.core.common.value_objects.visibility import Visibility
from app.base.outbound.exceptions import StorageError
from app.base.outbound.persistence_sqla.mappings.user_profile_visibility import user_profile_visibilities_table


class SqlaUserProfileVisibilityRepository(UserProfileVisibilityRepository):
    """
    Writes a person's choice into user_profile_visibilities (docs/plans/18-public-profiles.md,
    Step 8; Decision 13) with one Postgres upsert, INSERT ... ON CONFLICT DO UPDATE, as the
    Postgres rate-limit store counts: the first choice adds the row, a later one replaces it, and
    two requests at once can't add two. Committed by the use case's transaction.
    """

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def set_visibility(self, user_id: UserId, visibility: Visibility) -> None:
        stmt = insert(user_profile_visibilities_table).values(user_id=user_id, visibility=visibility)
        stmt = stmt.on_conflict_do_update(
            index_elements=[user_profile_visibilities_table.c.user_id],
            set_={"visibility": stmt.excluded.visibility},
        )
        try:
            await self._session.execute(stmt)
        except SQLAlchemyError as e:
            raise StorageError from e
