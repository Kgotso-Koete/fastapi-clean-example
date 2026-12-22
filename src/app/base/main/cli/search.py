"""
`search reindex` (docs/plans/11-search.md, Step 12; Decision 20; SCH.D4.OP.J1.A2): rebuilds every
search index from Postgres, after an admin login. Run it once after switching SEARCH_BACKEND to
elasticsearch, and whenever an index may have drifted (an Elasticsearch outage, a restore):

    make cli args='search reindex'

Searches keep answering while it runs, and running it twice leaves the same documents. On Postgres
there is nothing to rebuild: it keeps its own indexes with the rows, and the command says so.
"""

import asyncio
import json
from dataclasses import asdict
from typing import Any

import click

from app.base.core.commands.rebuild_search_indexes import RebuildSearchIndexes
from app.base.main.cli.errors import handle_errors
from app.base.outbound.search_backend import SearchBackend


@click.command(name="reindex")
@click.pass_context
@handle_errors
def reindex_command(ctx: click.Context) -> None:
    """Rebuild every search index from Postgres (admins only)."""

    async def _execute() -> dict[str, Any]:
        async with ctx.obj["container"]() as request_container:
            backend: SearchBackend = await request_container.get(SearchBackend)
            interactor: RebuildSearchIndexes = await request_container.get(RebuildSearchIndexes)
            rebuilt = await interactor.execute()
            # The backend too, so an empty list on Postgres reads as "nothing to rebuild".
            return {"backend": backend.name, "rebuilt": [asdict(index) for index in rebuilt]}

    # JSON, as the other commands print, so a script can compare the counts with Postgres.
    click.echo(json.dumps(asyncio.run(_execute()), indent=2))


def make_search_group() -> click.Group:
    @click.group(name="search")
    def search_group() -> None:
        """Search's upkeep (docs/plans/11-search.md)."""

    search_group.add_command(reindex_command)
    return search_group
