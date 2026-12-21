from datetime import UTC, datetime

import pytest

from app.base.core.commands.ports.expired_data_purger import ExpiredDataPurger, PurgeCounts
from app.base.core.commands.purge_expired_data import PurgeExpiredData
from app.base.core.common.value_objects.utc_datetime import UtcDatetime
from tests.base.unit.core.commands.api_keys.factories import FakeTransactionManager, FakeUtcTimer
from tests.base.unit.core.common.authorization.factories import create_current_user_service
from tests.base.unit.core.common.services.factories import create_user

# Keeping personal information no longer than needed (docs/plans/user-stories/17-security-user-stories.md).
pytestmark = pytest.mark.story("SEC.D5.SY.J1.A1")

# PurgeExpiredData (docs/plans/17-security.md, Step 5f; shrunk by Decision 69): the `retention purge`
# CLI command, run by cron. It deletes ended login sessions and rate-limit counts whose window is
# over, both by their own expiry time, so neither table grows for ever (POPIA s14).

NOW = datetime(2026, 6, 1, 12, 0, tzinfo=UTC)


class _FakePurger(ExpiredDataPurger):
    def __init__(self, calls: list[str]) -> None:
        self._calls = calls
        self.asked_at: list[UtcDatetime] = []

    async def purge(self, *, now: UtcDatetime) -> PurgeCounts:
        self._calls.append("purge")
        self.asked_at.append(now)
        return PurgeCounts(sessions=3, rate_limit_counts=40)


class _LoggingTransactionManager(FakeTransactionManager):
    def __init__(self, calls: list[str]) -> None:
        super().__init__()
        self._calls = calls

    async def commit(self) -> None:
        self._calls.append("commit")
        await super().commit()


async def test_purges_what_has_expired_by_now_commits_and_reports_the_counts() -> None:
    calls: list[str] = []
    purger = _FakePurger(calls)
    sut = PurgeExpiredData(
        # Any logged-in account may run it; asking for the caller is what makes the CLI check the
        # login at all.
        current_user_service=create_current_user_service(create_user()),
        expired_data_purger=purger,
        utc_timer=FakeUtcTimer(UtcDatetime(NOW)),
        transaction_manager=_LoggingTransactionManager(calls),
    )

    counts = await sut.execute()

    assert purger.asked_at == [UtcDatetime(NOW)]
    assert calls == ["purge", "commit"]
    # What was deleted, for the cron job's log.
    assert counts == PurgeCounts(sessions=3, rate_limit_counts=40)
