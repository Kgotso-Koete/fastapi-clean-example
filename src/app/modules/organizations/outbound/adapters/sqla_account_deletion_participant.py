"""
Organizations' part in deleting an account (docs/plans/17-security.md, Step 5d; Decision 79;
SEC.D5.US.J1.A3).

Implements base's AccountDeletionParticipant, listed in Organizations' main/module.py: base asks it
what the user is the last Owner of, and deletes those organizations when the user chooses to, all
in the deletion's own transaction. Without it, deleting the account would cascade the user's
memberships away and leave those organizations with no Owner at all (ORG.D3.OM.J3.A5).
"""

from typing import Any

from sqlalchemy import Select, delete, exists, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.base.core.commands.ports.utc_timer import UtcTimer
from app.base.core.common.entities.types_ import UserId
from app.base.core.common.events.domain_event import DomainEvent
from app.base.core.common.ports.account_deletion_participant import AccountDeletionParticipant, SoleOwnedItem
from app.base.outbound.exceptions import StorageError
from app.base.outbound.persistence_sqla.mappings.user import users_table
from app.modules.organizations.core.common.entities.organization import OrganizationId
from app.modules.organizations.core.common.entities.organization_membership import OrganizationRole
from app.modules.organizations.core.common.events.organization_deleted import OrganizationDeletedEvent
from app.modules.organizations.outbound.persistence_sqla.mappings.organization import organizations_table
from app.modules.organizations.outbound.persistence_sqla.mappings.organization_membership import (
    organization_memberships_table,
)

_organizations = organizations_table
_memberships = organization_memberships_table

# The word a frontend shows beside each item's name.
ITEM_KIND = "organization"


def _sole_owned_organizations(user_id: UserId) -> Select[Any]:
    """The organizations this user is the last accepted, active Owner of, oldest first."""
    mine = _memberships.alias("mine")
    other = _memberships.alias("other")
    # Another accepted Owner whose account is active: count_owners's rule (ORG.D3.OM.J3.A5), so a
    # deactivated Owner, who can't log in to run it, doesn't count, and nor does a pending invite.
    another_active_owner = exists(
        select(other.c.id)
        .join(users_table, users_table.c.id == other.c.user_id)
        .where(other.c.organization_id == mine.c.organization_id)
        .where(other.c.user_id != user_id)
        .where(other.c.role == OrganizationRole.OWNER)
        .where(other.c.accepted_at.is_not(None))
        .where(users_table.c.is_active.is_(True))
    )
    return (
        select(_organizations.c.id, _organizations.c.name)
        .join(mine, mine.c.organization_id == _organizations.c.id)
        .where(mine.c.user_id == user_id)
        .where(mine.c.role == OrganizationRole.OWNER)
        .where(mine.c.accepted_at.is_not(None))
        .where(~another_active_owner)
        .order_by(_organizations.c.created_at.asc(), _organizations.c.id.asc())
    )


class SqlaAccountDeletionParticipant(AccountDeletionParticipant):
    def __init__(self, session: AsyncSession, utc_timer: UtcTimer) -> None:
        self._session = session
        # For the time on each OrganizationDeletedEvent (docs/plans/11-search.md, Step 11).
        self._utc_timer = utc_timer

    async def sole_owned_items(self, user_id: UserId) -> list[SoleOwnedItem]:
        try:
            rows = (await self._session.execute(_sole_owned_organizations(user_id))).all()
        except SQLAlchemyError as e:
            raise StorageError from e
        return [SoleOwnedItem(kind=ITEM_KIND, id=row.id, name=row.name) for row in rows]

    async def delete_sole_owned_items(self, user_id: UserId) -> list[DomainEvent]:
        # One statement, as an Owner's own delete does (ORG.D1.OM.J1.A3): every membership and
        # invitation goes with its organization (ON DELETE CASCADE). Its members aren't emailed,
        # as an ordinary delete emails nobody (Decision 80).
        sole_owned_ids = _sole_owned_organizations(user_id).with_only_columns(_organizations.c.id).order_by(None)
        try:
            # RETURNING hands back the ids actually deleted, so each event names a row that went.
            deleted_ids = (
                (
                    await self._session.execute(
                        delete(_organizations)
                        .where(_organizations.c.id.in_(sole_owned_ids))
                        .returning(_organizations.c.id)
                    )
                )
                .scalars()
                .all()
            )
        except SQLAlchemyError as e:
            raise StorageError from e
        # One per organization, so the search index drops each (docs/plans/11-search.md, Step 11;
        # Decision 18). Raised by the account's deletion, which owns the commit.
        now = self._utc_timer.now.value
        return [
            OrganizationDeletedEvent(occurred_at=now, organization_id=OrganizationId(organization_id))
            for organization_id in deleted_ids
        ]
