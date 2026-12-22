"""
RebuildSearchIndexes (docs/plans/11-search.md, Step 12; Decision 20; SCH.D4.OP.J1.A2): the
`search reindex` CLI command's use case. After an admin login, it rebuilds every search index from
Postgres, base's accounts index first, then each unit's, and reports what each wrote.

Each index is rebuilt by a SearchIndexRebuilder, a port base owns: base has its own, and each unit
lists its own in its main/module.py (SEARCH_INDEX_REBUILDERS), so one command reaches Organizations'
index without base importing Organizations.
"""

import pytest

from app.base.core.commands.ports.search_index_rebuilder import (
    RebuiltIndex,
    SearchIndexRebuilder,
    SearchIndexRebuilders,
)
from app.base.core.commands.rebuild_search_indexes import RebuildSearchIndexes
from app.base.core.common.authorization.exceptions import AuthorizationError
from app.base.core.common.entities.types_ import UserRole
from tests.base.unit.core.common.authorization.factories import create_current_user_service
from tests.base.unit.core.common.services.factories import create_super_user, create_user

pytestmark = pytest.mark.story("SCH.D4.OP.J1.A2")


class _RecordingRebuilder(SearchIndexRebuilder):
    """Reports the index it stands for, and logs each rebuild in the shared order."""

    def __init__(self, calls: list[str], index: str, documents: int) -> None:
        self._calls = calls
        self._result = RebuiltIndex(index=index, documents=documents)

    async def rebuild(self) -> RebuiltIndex:
        self._calls.append(self._result.index)
        return self._result


def _sut(role: UserRole, calls: list[str]) -> RebuildSearchIndexes:
    caller = create_super_user() if role == UserRole.SUPER_ADMIN else create_user(role=role)
    return RebuildSearchIndexes(
        current_user_service=create_current_user_service(caller),
        rebuilders=SearchIndexRebuilders(
            (
                _RecordingRebuilder(calls, "search_accounts", 12),
                _RecordingRebuilder(calls, "search_organizations", 5),
            )
        ),
    )


@pytest.mark.parametrize("role", [UserRole.ADMIN, UserRole.SUPER_ADMIN])
async def test_an_admin_rebuilds_every_index_in_order_and_sees_what_each_wrote(role: UserRole) -> None:
    calls: list[str] = []

    rebuilt = await _sut(role, calls).execute()

    assert calls == ["search_accounts", "search_organizations"]
    assert rebuilt == [
        RebuiltIndex(index="search_accounts", documents=12),
        RebuiltIndex(index="search_organizations", documents=5),
    ]


async def test_a_plain_user_is_refused_and_nothing_is_rebuilt() -> None:
    # The same rule as account search: managing ordinary accounts, so an ADMIN or above. Whoever
    # runs the CLI has a shell on the server, but a rebuild reads every account, so the login must
    # be an admin's (SCH.D4.OP.J1.A2).
    calls: list[str] = []

    with pytest.raises(AuthorizationError):
        await _sut(UserRole.USER, calls).execute()

    assert calls == []
