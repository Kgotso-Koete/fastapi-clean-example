from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.base.core.common.entities.user import User
from app.base.core.common.value_objects.username import Username
from app.base.core.common.value_objects.visibility import Visibility
from app.base.core.queries.ports.public_user_profile_reader import PublicUserProfileReader
from app.base.outbound.exceptions import ReaderError
from app.base.outbound.persistence_sqla.mappings.user import users_table
from app.base.outbound.persistence_sqla.mappings.user_profile_visibility import user_profile_visibilities_table


class SqlaPublicUserProfileReader(PublicUserProfileReader):
    """
    Finds a person for a visitor (docs/plans/18-public-profiles.md, Step 11; Decision 12): the User
    only when its account is active and has a row in user_profile_visibilities saying public. An
    account with no row never chose, so it is private: the inner join leaves it out, as it leaves
    out one made private, one deactivated and a username nobody has (PUB.D3.AT.J1.A1).

    The User comes with its images, which the users mapping loads with every user (plan 12,
    Decision 26), so the query use case can show the picture's link.
    """

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get_public_profile(self, username: Username) -> User | None:
        visibilities = user_profile_visibilities_table
        stmt = (
            select(User)
            .join(visibilities, visibilities.c.user_id == users_table.c.id)
            .where(
                users_table.c.username == username.value,
                users_table.c.is_active.is_(True),
                visibilities.c.visibility == Visibility.PUBLIC,
            )
        )
        try:
            return (await self._session.execute(stmt)).scalar_one_or_none()
        except SQLAlchemyError as e:
            raise ReaderError from e
