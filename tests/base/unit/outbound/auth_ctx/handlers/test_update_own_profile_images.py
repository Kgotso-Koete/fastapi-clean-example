"""
The answer to editing my own profile is my whole profile, picture included
(docs/plans/12-file-storage.md, Step 7; Decision 33): UpdateOwnProfile answers OwnProfileQm, as
GetOwnProfile does. In a file of its own, so test_update_own_profile.py stays as it was.
"""

from datetime import UTC, datetime

import pytest

from app.base.core.commands.ports.flusher import Flusher
from app.base.core.common.events.domain_event import DomainEvent
from app.base.core.common.ports.event_dispatcher import EventDispatcher
from app.base.core.common.value_objects.utc_datetime import UtcDatetime
from app.base.outbound.auth_ctx.handlers.update_own_profile import UpdateOwnProfile, UpdateOwnProfileRequest
from tests.base.unit.core.commands.api_keys.factories import FakeTransactionManager, FakeUtcTimer
from tests.base.unit.core.common.authorization.factories import create_current_user_service
from tests.base.unit.core.common.services.factories import create_user, create_user_service
from tests.base.unit.core.queries.test_own_profile_images import FakeFileLinks, add_picture, expected_image

pytestmark = pytest.mark.story("FIL.D1.US.J1.A2")


class _NoOpFlusher(Flusher):
    async def flush(self) -> None:
        pass


class _NoOpEventDispatcher(EventDispatcher):
    async def stage(self, events: list[DomainEvent]) -> None:
        pass

    async def dispatch(self, events: list[DomainEvent]) -> None:
        pass


async def test_the_answer_to_an_edit_is_my_whole_profile_picture_included() -> None:
    user = create_user()
    image = add_picture(user)
    sut = UpdateOwnProfile(
        current_user_service=create_current_user_service(user),
        user_service=create_user_service(),
        utc_timer=FakeUtcTimer(UtcDatetime(datetime(2026, 12, 25, 12, 0, tzinfo=UTC))),
        flusher=_NoOpFlusher(),
        transaction_manager=FakeTransactionManager(),
        event_dispatcher=_NoOpEventDispatcher(),
        file_links=FakeFileLinks(),
    )

    result = await sut.execute(UpdateOwnProfileRequest(description="I am Iron Man."))

    assert result.description == "I am Iron Man."
    assert result.images == [expected_image(image)]
