"""
Deleting my account, for the web app (docs/plans/17-security.md, Step 5d; Decisions 79 and 80;
SEC.D5.US.J1.A3). A provider of its own, so CoreProvider and AuthProvider stay as they were: delete
this file, its line in provider_registry.py and what it binds, and the app is as it was.
"""

from collections.abc import Sequence

from dishka import AsyncContainer, Provider, Scope, provide

from app.base.core.commands.ports.account_eraser import AccountEraser
from app.base.core.common.ports.account_deletion_participant import AccountDeletionParticipants
from app.base.main.modules import UNITS, Unit, collect_account_deletion_participants
from app.base.outbound.adapters.sqla_account_eraser import SqlaAccountEraser
from app.base.outbound.auth_ctx.handlers.delete_my_account import DeleteMyAccount


class AccountDeletionProvider(Provider):
    scope = Scope.REQUEST

    def __init__(self, units: Sequence[Unit] = UNITS) -> None:
        super().__init__()
        # The same units the web app registers, so every participant asked is one a unit's
        # provider binds.
        self._units = units

    account_eraser = provide(SqlaAccountEraser, provides=AccountEraser)
    delete_my_account = provide(DeleteMyAccount)

    @provide
    async def provide_account_deletion_participants(self, container: AsyncContainer) -> AccountDeletionParticipants:
        # Each unit lists its participants' classes (main/module.py); dishka builds each one here,
        # from this request's container, so they share the request's database session and
        # transaction with the deletion itself. The same way CoreProvider builds the handler
        # registry from each unit's subscriptions.
        participant_types = collect_account_deletion_participants(
            unit.ACCOUNT_DELETION_PARTICIPANTS for unit in self._units
        )
        return AccountDeletionParticipants(
            tuple([await container.get(participant_type) for participant_type in participant_types])
        )
