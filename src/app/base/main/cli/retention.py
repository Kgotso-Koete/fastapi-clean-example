"""
`retention purge` (docs/plans/17-security.md, Step 5f; SEC.D5.SY.J1.A1): deletes ended login sessions
and finished rate-limit counts, so neither table grows for ever. Meant for cron, logging in through
APP_CLI_USERNAME and APP_CLI_PASSWORD, for example every night at 03:00:

    0 3 * * * cd /path/to/app && make cli args='retention purge'
"""

import asyncio
import json
from dataclasses import asdict

import click

from app.base.core.commands.ports.expired_data_purger import PurgeCounts
from app.base.core.commands.purge_expired_data import PurgeExpiredData
from app.base.main.cli.errors import handle_errors


@click.command(name="purge")
@click.pass_context
@handle_errors
def purge_command(ctx: click.Context) -> None:
    """Delete ended sessions and finished rate-limit counts."""

    async def _execute() -> PurgeCounts:
        async with ctx.obj["container"]() as request_container:
            interactor: PurgeExpiredData = await request_container.get(PurgeExpiredData)
            return await interactor.execute()

    # JSON, as the other commands print, so cron's log can be read by a script too.
    click.echo(json.dumps(asdict(asyncio.run(_execute())), indent=2))


def make_retention_group() -> click.Group:
    @click.group(name="retention")
    def retention_group() -> None:
        """Deleting data whose time is up."""

    retention_group.add_command(purge_command)
    return retention_group
