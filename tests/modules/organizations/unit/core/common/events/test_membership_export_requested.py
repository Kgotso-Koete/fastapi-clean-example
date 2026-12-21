import uuid
from datetime import UTC, datetime

import pytest

from app.base.core.common.entities.types_ import UserId
from app.modules.organizations.core.common.events.membership_export_requested import MembershipExportRequestedEvent

# Emailing my data export (docs/plans/user-stories/17-security-user-stories.md).
pytestmark = pytest.mark.story("SEC.D5.US.J1.A1")

# MembershipExportRequestedEvent (docs/plans/17-security.md, Step 5b-5; Decisions 72, 73 and 76):
# raised when a user asks for their memberships export by email. The handler runs after the
# request, maybe in the Celery worker, so the event carries whose rows to read and where to send
# them; with CELERY_ENABLED=true it travels through the outbox as JSON, so it must come back intact.


def _event() -> MembershipExportRequestedEvent:
    return MembershipExportRequestedEvent(
        occurred_at=datetime(2026, 6, 1, 12, 30, tzinfo=UTC),
        user_id=UserId(uuid.uuid4()),
        email="peter.parker@dailybugle.com",
    )


def test_survives_the_trip_through_the_outbox() -> None:
    event = _event()

    assert MembershipExportRequestedEvent.from_payload(event.to_payload()) == event
