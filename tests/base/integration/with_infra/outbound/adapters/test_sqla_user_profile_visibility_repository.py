import pytest
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.base.core.common.entities.types_ import UserId
from app.base.core.common.services.user import UserService
from app.base.core.common.value_objects.visibility import Visibility
from app.base.outbound.adapters.sqla_user_profile_visibility_repository import SqlaUserProfileVisibilityRepository
from app.base.outbound.persistence_sqla.mappings.user import users_table
from app.base.outbound.persistence_sqla.mappings.user_profile_visibility import user_profile_visibilities_table
from tests.base.integration.with_infra.factories import create_user

# A person's choice of who may see their profile (docs/plans/18-public-profiles.md, Step 8;
# Decisions 4, 13 and 14), kept in a table of its own beside the original author's users table,
# whose User entity doesn't change. Built against it_session directly, with no DI container, as the
# other base adapters' tests are.
pytestmark = [pytest.mark.story("PUB.D2.US.J1.A1"), pytest.mark.story("PUB.D2.US.J1.A2")]


async def _persist_user(it_session: AsyncSession, it_user_service: UserService) -> UserId:
    user = create_user(it_user_service)
    it_session.add(user)
    await it_session.commit()
    return user.id_


async def _stored(it_session: AsyncSession, user_id: UserId) -> list[Visibility]:
    # Every row for this account, read straight from Postgres: one at most, or none.
    rows = await it_session.execute(
        select(user_profile_visibilities_table.c.visibility).where(user_profile_visibilities_table.c.user_id == user_id)
    )
    return list(rows.scalars())


async def test_making_a_profile_public_stores_one_row(
    it_session: AsyncSession,
    it_user_service: UserService,
) -> None:
    user_id = await _persist_user(it_session, it_user_service)

    await SqlaUserProfileVisibilityRepository(it_session).set_visibility(user_id, Visibility.PUBLIC)
    await it_session.commit()

    assert await _stored(it_session, user_id) == [Visibility.PUBLIC]


async def test_changing_it_again_replaces_the_row_rather_than_adding_one(
    it_session: AsyncSession,
    it_user_service: UserService,
) -> None:
    user_id = await _persist_user(it_session, it_user_service)
    sut = SqlaUserProfileVisibilityRepository(it_session)
    await sut.set_visibility(user_id, Visibility.PUBLIC)
    await it_session.commit()

    await sut.set_visibility(user_id, Visibility.PRIVATE)
    await it_session.commit()

    assert await _stored(it_session, user_id) == [Visibility.PRIVATE]


async def test_deleting_the_account_deletes_its_choice(
    it_session: AsyncSession,
    it_user_service: UserService,
) -> None:
    # The database's ON DELETE CASCADE (Decision 14): an account's deletion, however it is done
    # (SEC.D5.US.J1.A3), takes its row with it and needs no code.
    user_id = await _persist_user(it_session, it_user_service)
    await SqlaUserProfileVisibilityRepository(it_session).set_visibility(user_id, Visibility.PUBLIC)
    await it_session.commit()
    it_session.expunge_all()

    await it_session.execute(delete(users_table).where(users_table.c.id == user_id))
    await it_session.commit()

    assert await _stored(it_session, user_id) == []
