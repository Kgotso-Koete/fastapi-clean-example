from collections.abc import Mapping
from typing import Any
from unittest.mock import AsyncMock

import pytest
from dishka import Provider, Scope, make_async_container, provide
from dishka.exceptions import NoFactoryError
from elasticsearch import AsyncElasticsearch
from sqlalchemy.ext.asyncio import AsyncSession

from app.base.core.commands.ports.transaction_manager import TransactionManager
from app.base.core.commands.ports.utc_timer import UtcTimer
from app.base.core.common.authorization.current_user_service import CurrentUserService
from app.base.core.common.ports.email_sender import EmailSender
from app.base.core.common.ports.event_dispatcher import EventDispatcher
from app.base.core.common.ports.file_inspector import FileInspector
from app.base.core.common.ports.file_links import FileLinks
from app.base.core.common.ports.file_storage import FileLimits, FileStorage
from app.base.core.common.ports.user_finder import UserFinder
from app.base.outbound.search_backend import SearchBackend
from app.modules.organizations.core.commands.accept_organization_invitation import AcceptOrganizationInvitation
from app.modules.organizations.core.commands.change_organization_member_role import ChangeOrganizationMemberRole
from app.modules.organizations.core.commands.create_organization import CreateOrganization
from app.modules.organizations.core.commands.decline_organization_invitation import DeclineOrganizationInvitation
from app.modules.organizations.core.commands.delete_organization import DeleteOrganization
from app.modules.organizations.core.commands.delete_organization_document import DeleteOrganizationDocument
from app.modules.organizations.core.commands.delete_organization_image import DeleteOrganizationImage
from app.modules.organizations.core.commands.invite_organization_member import InviteOrganizationMember
from app.modules.organizations.core.commands.ports.organization_document_repository import (
    OrganizationDocumentRepository,
)
from app.modules.organizations.core.commands.ports.organization_repository import OrganizationRepository
from app.modules.organizations.core.commands.remove_organization_member import RemoveOrganizationMember
from app.modules.organizations.core.commands.reorder_organization_images import ReorderOrganizationImages
from app.modules.organizations.core.commands.request_membership_export_email import RequestMembershipExportEmail
from app.modules.organizations.core.commands.update_organization import UpdateOrganization
from app.modules.organizations.core.commands.upload_organization_document import UploadOrganizationDocument
from app.modules.organizations.core.commands.upload_organization_image import UploadOrganizationImage
from app.modules.organizations.core.common.authorization.current_organization_service import CurrentOrganizationService
from app.modules.organizations.core.common.authorization.organization_ports import MembershipChecker
from app.modules.organizations.core.common.events.handlers.email_membership_export import EmailMembershipExport
from app.modules.organizations.core.common.ports.membership_export_reader import MembershipExportReader
from app.modules.organizations.core.queries.download_organization_document import DownloadOrganizationDocument
from app.modules.organizations.core.queries.export_my_memberships import ExportMyMemberships
from app.modules.organizations.core.queries.list_my_invitations import ListMyInvitations
from app.modules.organizations.core.queries.list_my_organizations import ListMyOrganizations
from app.modules.organizations.core.queries.list_organization_documents import ListOrganizationDocuments
from app.modules.organizations.core.queries.list_organization_members import ListOrganizationMembers
from app.modules.organizations.core.queries.ports.organization_document_reader import OrganizationDocumentReader
from app.modules.organizations.core.queries.ports.organization_reader import OrganizationReader
from app.modules.organizations.core.queries.ports.organization_search import OrganizationSearch
from app.modules.organizations.core.queries.search_my_organizations import SearchMyOrganizations
from app.modules.organizations.main.config.settings import OrganizationSettings
from app.modules.organizations.main.ioc.providers import (
    OrganizationsPublicApiProvider,
    OrganizationsWebProvider,
    OrganizationsWorkerProvider,
)
from app.modules.organizations.outbound.adapters.sqla_account_deletion_participant import (
    SqlaAccountDeletionParticipant,
)
from app.modules.organizations.outbound.adapters.sqla_membership_checker import SqlaMembershipChecker
from app.modules.organizations.outbound.adapters.sqla_organization_document_reader import (
    SqlaOrganizationDocumentReader,
)
from app.modules.organizations.outbound.adapters.sqla_organization_document_repository import (
    SqlaOrganizationDocumentRepository,
)
from app.modules.organizations.outbound.adapters.sqla_organization_reader import SqlaOrganizationReader
from app.modules.organizations.outbound.adapters.sqla_organization_repository import SqlaOrganizationRepository
from app.modules.organizations.outbound.adapters.sqla_organization_search import SqlaOrganizationSearch

# Organizations' own providers, one per entrypoint that serves its routes
# (docs/plans/16-modular-monolith.md, Decision 13: a unit brings its providers
# per entrypoint). Each test builds a small real dishka container from one of
# them, so what is checked is what dishka actually builds.

# Each port or use case the web app binds for Organizations today, mapped to the
# class it resolves to (tests/base/characterisation/main/test_container_bindings.py,
# BINDINGS). A use case resolves to itself.
WEB_BINDINGS: Mapping[Any, type[Any]] = {
    OrganizationRepository: SqlaOrganizationRepository,
    MembershipChecker: SqlaMembershipChecker,
    OrganizationReader: SqlaOrganizationReader,
    CurrentOrganizationService: CurrentOrganizationService,
    CreateOrganization: CreateOrganization,
    InviteOrganizationMember: InviteOrganizationMember,
    AcceptOrganizationInvitation: AcceptOrganizationInvitation,
    DeclineOrganizationInvitation: DeclineOrganizationInvitation,
    RemoveOrganizationMember: RemoveOrganizationMember,
    ChangeOrganizationMemberRole: ChangeOrganizationMemberRole,
    UpdateOrganization: UpdateOrganization,
    DeleteOrganization: DeleteOrganization,
    ListMyOrganizations: ListMyOrganizations,
    ListMyInvitations: ListMyInvitations,
    ListOrganizationMembers: ListOrganizationMembers,
    # The user's data export (docs/plans/17-security.md, Step 5b-2): web only.
    ExportMyMemberships: ExportMyMemberships,
    # The export's read, a port of its own in core/common (Decision 76).
    MembershipExportReader: SqlaOrganizationReader,
    # The emailed export (Step 5b-5): the POST's command, and the handler, which runs inline in
    # the web process when Celery is off.
    RequestMembershipExportEmail: RequestMembershipExportEmail,
    EmailMembershipExport: EmailMembershipExport,
    # Organizations' part in deleting an account (Step 5d; Decision 79).
    SqlaAccountDeletionParticipant: SqlaAccountDeletionParticipant,
    # Organization search (docs/plans/11-search.md, Steps 6 and 10): web only, on Postgres by default.
    OrganizationSearch: SqlaOrganizationSearch,
    SearchMyOrganizations: SearchMyOrganizations,
    # An organization's images (docs/plans/12-file-storage.md, Step 8): web only.
    UploadOrganizationImage: UploadOrganizationImage,
    ReorderOrganizationImages: ReorderOrganizationImages,
    DeleteOrganizationImage: DeleteOrganizationImage,
    # An organization's documents (Step 9): web only.
    OrganizationDocumentRepository: SqlaOrganizationDocumentRepository,
    OrganizationDocumentReader: SqlaOrganizationDocumentReader,
    UploadOrganizationDocument: UploadOrganizationDocument,
    DeleteOrganizationDocument: DeleteOrganizationDocument,
    ListOrganizationDocuments: ListOrganizationDocuments,
    DownloadOrganizationDocument: DownloadOrganizationDocument,
}

# The worker's (Step 5b-5): only the emailed export's handler and its read, for when Celery is on.
WORKER_BINDINGS: Mapping[Any, type[Any]] = {
    MembershipExportReader: SqlaOrganizationReader,
    EmailMembershipExport: EmailMembershipExport,
}

# The public API's: the two read-only routes and what they need, no writes.
PUBLIC_API_BINDINGS: Mapping[Any, type[Any]] = {
    OrganizationReader: SqlaOrganizationReader,
    MembershipChecker: SqlaMembershipChecker,
    CurrentOrganizationService: CurrentOrganizationService,
    ListMyOrganizations: ListMyOrganizations,
    ListOrganizationMembers: ListOrganizationMembers,
}


# Stands in for what each entrypoint's base providers bind, and Organizations
# uses but never binds itself: the database session, the current user, the
# user lookup, the clock, the transaction, event dispatch, and the settings the
# composition root loads. Mocks, because only the wiring is under test.
class FakeBaseProvider(Provider):
    scope = Scope.REQUEST

    @provide
    def provide_session(self) -> AsyncSession:
        return AsyncMock()

    @provide
    def provide_current_user_service(self) -> CurrentUserService:
        return AsyncMock()

    @provide
    def provide_user_finder(self) -> UserFinder:
        return AsyncMock()

    @provide
    def provide_utc_timer(self) -> UtcTimer:
        return AsyncMock()

    @provide
    def provide_transaction_manager(self) -> TransactionManager:
        return AsyncMock()

    @provide
    def provide_event_dispatcher(self) -> EventDispatcher:
        return AsyncMock()

    @provide(scope=Scope.APP)
    def provide_organization_settings(self) -> OrganizationSettings:
        return OrganizationSettings()

    # Bound by shared at every entrypoint that sends email; the export's handler sends one.
    @provide
    def provide_email_sender(self) -> EmailSender:
        return AsyncMock()

    # Bound by base's SearchProvider in the web app (docs/plans/11-search.md, Step 10): which search
    # backend answers, and the shared Elasticsearch client. Postgres here, so the binding below is
    # the default adapter.
    @provide(scope=Scope.APP)
    def provide_search_backend(self) -> SearchBackend:
        return SearchBackend(name="postgres")

    @provide(scope=Scope.APP)
    def provide_elasticsearch_client(self) -> AsyncElasticsearch:
        return AsyncMock()

    # Bound by shared's storage provider in the web app (docs/plans/12-file-storage.md, Step 8;
    # Decision 37): where files go, how they're checked, and the limits every owner shares.
    @provide(scope=Scope.APP)
    def provide_file_storage(self) -> FileStorage:
        return AsyncMock()

    @provide(scope=Scope.APP)
    def provide_file_inspector(self) -> FileInspector:
        return AsyncMock()

    @provide(scope=Scope.APP)
    def provide_file_limits(self) -> FileLimits:
        return FileLimits(image_max_bytes=5 * 1024 * 1024, document_max_bytes=10 * 1024 * 1024, documents_max=10)

    # Bound by shared in both apps (Decision 34): the images' links in the organization lists
    # (Decision 38), read-only so the public API can show them.
    @provide(scope=Scope.APP)
    def provide_file_links(self) -> FileLinks:
        return AsyncMock()


@pytest.mark.parametrize(
    ("organizations_provider", "bindings"),
    [
        pytest.param(OrganizationsWebProvider, WEB_BINDINGS, id="web"),
        pytest.param(OrganizationsPublicApiProvider, PUBLIC_API_BINDINGS, id="public_api"),
        pytest.param(OrganizationsWorkerProvider, WORKER_BINDINGS, id="worker"),
    ],
)
async def test_each_entrypoints_provider_builds_todays_organizations_bindings(
    organizations_provider: type[Provider],
    bindings: Mapping[Any, type[Any]],
) -> None:
    # Exactly today's bindings, each resolving to today's class, built per request.
    container = make_async_container(organizations_provider(), FakeBaseProvider())
    async with container() as request_container:
        for port, concrete in bindings.items():
            assert isinstance(await request_container.get(port), concrete), port
    await container.close()


@pytest.mark.story("ORG.D4.IN.J1.A1")
async def test_the_public_api_provider_binds_no_organization_writes() -> None:
    # Writes stay off the public API until API keys can be scoped
    # (docs/plans/9-organizations.md, Step 15; test_container_bindings.py, ABSENT).
    container = make_async_container(OrganizationsPublicApiProvider(), FakeBaseProvider())
    async with container() as request_container:
        with pytest.raises(NoFactoryError):
            await request_container.get(OrganizationRepository)
    await container.close()
