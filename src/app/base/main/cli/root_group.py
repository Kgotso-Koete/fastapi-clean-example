import asyncio

import click

from app.base.main.cli.container import build_cli_container, close_cli_container
from app.base.main.cli.retention import make_retention_group
from app.base.main.cli.search import make_search_group
from app.base.main.cli.users.group import make_users_group
from app.base.main.config.production_safety import check_production_safety_from_environment


@click.group()
@click.option("--username", "-u", envvar="APP_CLI_USERNAME", prompt=True)
@click.option("--password", "-p", envvar="APP_CLI_PASSWORD", prompt=True, hide_input=True)
@click.pass_context
def root_group(ctx: click.Context, username: str, password: str) -> None:
    """
    This app's CLI -- runs core commands/queries directly against the
    database, without HTTP/FastAPI involved. Prompts for --username/
    --password (or reads APP_CLI_USERNAME/APP_CLI_PASSWORD, for unattended/
    cron use, mirroring psql's PGPASSWORD precedent) and builds this
    invocation's one Dishka container up front; each subcommand resolves
    its own interactor from it, and verifying the credentials (via
    CurrentUserService -> CliIdentityProvider) happens lazily, the first
    time that subcommand actually needs the current user.
    """
    # The production safety check (docs/plans/17-security.md, Step 0b; Decision 22), before the
    # container is built. Every CLI command passes through here first, and the CLI creates users
    # (which sends a welcome email), so with ENVIRONMENT=production and an unsafe setting no
    # command runs: it stops here, naming every problem. In development it does nothing.
    check_production_safety_from_environment()

    ctx.obj = {"container": build_cli_container(username=username, password=password)}
    ctx.call_on_close(lambda: asyncio.run(close_cli_container()))


root_group.add_command(make_users_group())
# Deleting data whose time is up (docs/plans/17-security.md, Step 5f).
root_group.add_command(make_retention_group())
# Rebuilding the search indexes (docs/plans/11-search.md, Step 12).
root_group.add_command(make_search_group())
