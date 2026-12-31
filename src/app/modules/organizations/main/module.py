"""
How Organizations plugs into the app (docs/plans/16-modular-monolith.md, "A
unit's interface" and Decision 13): the names the registry in
src/app/base/main/modules.py reads from every unit. This file imports nothing
from src/app/base/main/ (the unit-order import rule forbids it); mypy checks it
against the registry's Unit Protocol through the UNITS list there.

Organizations owns organizations, their members and their invitations.
Everything it owns lives here: its core, routes, adapters, table mappings,
providers and development data.
"""

from collections.abc import Awaitable, Callable, Mapping, Sequence
from typing import Any

from dishka import Provider
from fastapi import APIRouter

from app.base.core.commands.ports.search_index_rebuilder import SearchIndexRebuilder
from app.base.core.common.events.domain_event import DomainEvent
from app.base.core.common.ports.account_deletion_participant import AccountDeletionParticipant
from app.base.core.common.ports.event_handler import EventHandler
from app.modules.organizations.core.common.events.handlers.delete_organization_files import DeleteOrganizationFiles
from app.modules.organizations.core.common.events.handlers.email_membership_export import EmailMembershipExport
from app.modules.organizations.core.common.events.handlers.sync_organization_search_index import (
    SyncOrganizationSearchIndex,
)
from app.modules.organizations.core.common.events.membership_export_requested import MembershipExportRequestedEvent
from app.modules.organizations.core.common.events.organization_created import OrganizationCreatedEvent
from app.modules.organizations.core.common.events.organization_deleted import OrganizationDeletedEvent
from app.modules.organizations.core.common.events.organization_updated import OrganizationUpdatedEvent
from app.modules.organizations.inbound.http.private_api.router import make_organizations_router
from app.modules.organizations.inbound.http.public_api.router import (
    make_organizations_router as make_public_organizations_router,
)
from app.modules.organizations.inbound.http.public_profiles.router import make_public_profiles_router
from app.modules.organizations.main.ioc.providers import (
    OrganizationsCliProvider,
    OrganizationsPublicApiProvider,
    OrganizationsWebProvider,
    OrganizationsWorkerProvider,
)
from app.modules.organizations.main.seed import seed_organizations
from app.modules.organizations.outbound.adapters.elasticsearch_organizations_index_rebuilder import (
    ElasticsearchOrganizationsIndexRebuilder,
)
from app.modules.organizations.outbound.adapters.sqla_account_deletion_participant import (
    SqlaAccountDeletionParticipant,
)
from app.modules.organizations.outbound.persistence_sqla.mappings.organization import map_organizations_table
from app.modules.organizations.outbound.persistence_sqla.mappings.organization_document import (
    map_organization_documents_table,
)
from app.modules.organizations.outbound.persistence_sqla.mappings.organization_image import (
    map_organization_images_table,
)
from app.modules.organizations.outbound.persistence_sqla.mappings.organization_membership import (
    map_organization_memberships_table,
)
from app.modules.organizations.outbound.persistence_sqla.mappings.organization_search_index import (
    map_organization_search_index,
)

# The name other units use for this one in their NEEDS.
NAME: str = "organizations"

# Organizations needs no other unit: it depends only on base.
NEEDS: tuple[str, ...] = ()

# It handles no events at any entrypoint. It raises one,
# OrganizationInvitationCreatedEvent, which Notifications handles. The type is
# spelled out rather than imported as the registry's Subscriptions alias, which
# lives in src/app/base/main/ and may not be imported here.
# The emailed memberships export (docs/plans/17-security.md, Step 5b-5; Decision 76): Organizations
# emails its own data, so it subscribes its own handler. The CLI never asks for an export.
WEB_SUBSCRIPTIONS: Mapping[type[DomainEvent], Sequence[type[EventHandler[Any]]]] = {
    MembershipExportRequestedEvent: (EmailMembershipExport,),
    # Keeping the organization search index in step (docs/plans/11-search.md, Step 11; Decisions 18
    # and 19). Deleted with its last Owner's account too: base raises that event for it.
    OrganizationCreatedEvent: (SyncOrganizationSearchIndex,),
    OrganizationUpdatedEvent: (SyncOrganizationSearchIndex,),
    # A deleted organization's files leave storage too (docs/plans/12-file-storage.md, Step 10;
    # Decision 18), whether DeleteOrganization or its last Owner's account deletion raised it.
    OrganizationDeletedEvent: (SyncOrganizationSearchIndex, DeleteOrganizationFiles),
}
CLI_SUBSCRIPTIONS: Mapping[type[DomainEvent], Sequence[type[EventHandler[Any]]]] = {}

# Its dishka providers at each entrypoint (main/ioc/providers.py): the web app's
# binds its ports and use cases, the public API's what its two read-only routes
# need. The CLI's and the worker's are said beside them.
WEB_PROVIDERS: tuple[type[Provider], ...] = (OrganizationsWebProvider,)
PUBLIC_API_PROVIDERS: tuple[type[Provider], ...] = (OrganizationsPublicApiProvider,)
# The CLI rebuilds its search index (`search reindex`; docs/plans/11-search.md, Step 12).
CLI_PROVIDERS: tuple[type[Provider], ...] = (OrganizationsCliProvider,)
# The worker builds the emailed export when CELERY_ENABLED=true (Step 5b-5).
WORKER_PROVIDERS: tuple[type[Provider], ...] = (OrganizationsWorkerProvider,)

# Its table-mapping functions, called by map_tables() after base's own tables:
# organizations first, then organization_memberships, today's order. They live
# in this module's outbound/persistence_sqla/mappings/. The type is spelled out
# rather than imported as the registry's TableMapping alias, which lives in
# src/app/base/main/.
# The last one adds organization search's GIN index to the organizations table
# (docs/plans/11-search.md, Step 5).
TABLE_MAPPINGS: tuple[Callable[[], None], ...] = (
    # An organization's images (docs/plans/12-file-storage.md, Step 8), mapped before the
    # organizations table whose `images` link loads them.
    map_organization_images_table,
    map_organizations_table,
    map_organization_memberships_table,
    map_organization_search_index,
    # An organization's documents (docs/plans/12-file-storage.md, Step 9): a table of their own,
    # pointed at by the organization's id.
    map_organization_documents_table,
)

# Its development-data seed functions (main/seed.py), which scripts/seed_db.py
# runs after base's own users and API keys when SEED_DB_WITH_TEST_DATA=true. The
# type is spelled out rather than imported as the registry's Seed Protocol,
# which lives in src/app/base/main/.
SEEDS: tuple[Callable[..., Awaitable[None]], ...] = (seed_organizations,)

# Its part in deleting an account (docs/plans/17-security.md, Step 5d; Decision 79): which
# organizations the user is the last Owner of, and deleting them when the user asks. Bound by
# OrganizationsWebProvider.
ACCOUNT_DELETION_PARTICIPANTS: tuple[type[AccountDeletionParticipant], ...] = (SqlaAccountDeletionParticipant,)

# Its search index, for `search reindex` (docs/plans/11-search.md, Step 12; Decision 20). Bound by
# OrganizationsCliProvider.
SEARCH_INDEX_REBUILDERS: tuple[type[SearchIndexRebuilder], ...] = (ElasticsearchOrganizationsIndexRebuilder,)


# Its private routers, under /api/v1 in the web app. Every route requires the
# session cookie (APIKeyCookie, which also puts the cookie security scheme in
# the OpenAPI document), so the router takes the cookie's name. The routes
# live in this module's inbound/http/private_api/.
# The image and document upload routes take their own body limits (docs/plans/12-file-storage.md,
# Decision 36).
# The second router is the exception: an organization's public profile, which anyone may read
# without the cookie (docs/plans/18-public-profiles.md, Step 7), in inbound/http/public_profiles/.
def make_web_routers(
    *, cookie_name: str, document_upload_max_body_bytes: int, image_upload_max_body_bytes: int
) -> Sequence[APIRouter]:
    return (
        make_organizations_router(
            cookie_name=cookie_name,
            document_upload_max_body_bytes=document_upload_max_body_bytes,
            image_upload_max_body_bytes=image_upload_max_body_bytes,
        ),
        make_public_profiles_router(),
    )


# Its public routers, under /public/v1 in the public API: the two read-only
# routes an API key may call. They live in this module's
# inbound/http/public_api/.
def make_public_routers() -> Sequence[APIRouter]:
    return (make_public_organizations_router(),)
