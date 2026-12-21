import json
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from click.testing import CliRunner
from sqlalchemy import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.base.core.common.entities.user import User
from app.base.main.cli.root_group import root_group
from app.base.outbound.persistence_sqla.mappings.auth_session import auth_sessions_table

# Keeping personal information no longer than needed (docs/plans/user-stories/17-security-user-stories.md).
pytestmark = pytest.mark.story("SEC.D5.SY.J1.A1")

# `retention purge` (docs/plans/17-security.md, Step 5f), the command cron runs: through the real CLI,
# it deletes ended sessions and finished rate-limit counts and prints how many. Like every CLI
# command it logs in first (unattended through APP_CLI_USERNAME and APP_CLI_PASSWORD).


@pytest.fixture
async def ended_session(it_session: AsyncSession, it_cli_user: User) -> None:
    # A login session that ended ten minutes ago. A fixture, not the test: the CLI runs its own
    # asyncio.run(), which can't start inside an async test's running event loop, so the CLI tests
    # are plain functions, as in the rest of this folder.
    now = datetime.now(UTC)
    await it_session.execute(
        insert(auth_sessions_table).values(
            id=uuid4().hex,
            user_id=it_cli_user.id_,
            expiration=now - timedelta(minutes=10),
            created_at=now - timedelta(hours=1),
        )
    )
    await it_session.commit()


@pytest.mark.usefixtures("ended_session")
def test_purge_deletes_ended_sessions_and_prints_the_counts(it_cli_user: User, it_cli_raw_password: str) -> None:
    result = CliRunner().invoke(
        root_group,
        ["--username", it_cli_user.username.value, "--password", it_cli_raw_password, "retention", "purge"],
    )

    assert result.exit_code == 0, result.output
    # JSON, as the other commands print, so cron's log can be read by a script too. The ended
    # session is counted (the CLI's own login makes none); the purger's integration test proves
    # the rows are gone.
    assert json.loads(result.output)["sessions"] == 1


def test_purge_needs_a_real_login(it_cli_user: User) -> None:
    result = CliRunner().invoke(
        root_group,
        ["--username", it_cli_user.username.value, "--password", "definitely-the-wrong-one1!", "retention", "purge"],
    )

    assert result.exit_code != 0
    assert "Invalid username or password" in result.output
