"""
Organizations' dishka providers, one per entrypoint that serves its routes
(docs/plans/16-modular-monolith.md, Decision 13: a unit brings its own
providers per entrypoint). Each is named after the entrypoint it serves, like
Notifications' providers, and binds only what that entrypoint's routes need.

Neither binds what Organizations uses but doesn't own: the database session,
CurrentUserService, UserFinder, UtcTimer, TransactionManager and
EventDispatcher come from each entrypoint's base providers, and
OrganizationSettings from the settings the composition root loads.
"""

from dishka import Provider, Scope, provide
from elasticsearch import AsyncElasticsearch
from sqlalchemy.ext.asyncio import AsyncSession

from app.base.core.commands.ports.transaction_manager import TransactionManager
from app.base.core.commands.ports.utc_timer import UtcTimer
from app.base.core.common.ports.event_dispatcher import EventDispatcher
from app.base.core.common.ports.file_inspector import FileInspector
from app.base.core.common.ports.file_storage import FileLimits, FileStorage
from app.base.core.common.ports.user_finder import UserFinder
from app.base.outbound.search_backend import SearchBackend
from app.modules.organizations.core.commands.accept_organization_invitation import AcceptOrganizationInvitation
from app.modules.organizations.core.commands.change_organization_member_role import ChangeOrganizationMemberRole
from app.modules.organizations.core.commands.change_organization_visibility import ChangeOrganizationVisibility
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
from app.modules.organizations.core.common.events.handlers.delete_organization_files import DeleteOrganizationFiles
from app.modules.organizations.core.common.events.handlers.email_membership_export import EmailMembershipExport
from app.modules.organizations.core.common.events.handlers.sync_organization_search_index import (
    SyncOrganizationSearchIndex,
)
from app.modules.organizations.core.common.ports.membership_export_reader import MembershipExportReader
from app.modules.organizations.core.common.ports.organization_search_index import OrganizationSearchIndex
from app.modules.organizations.core.queries.download_organization_document import DownloadOrganizationDocument
from app.modules.organizations.core.queries.export_my_memberships import ExportMyMemberships
from app.modules.organizations.core.queries.get_public_organization_profile import GetPublicOrganizationProfile
from app.modules.organizations.core.queries.list_my_invitations import ListMyInvitations
from app.modules.organizations.core.queries.list_my_organizations import ListMyOrganizations
from app.modules.organizations.core.queries.list_organization_documents import ListOrganizationDocuments
from app.modules.organizations.core.queries.list_organization_members import ListOrganizationMembers
from app.modules.organizations.core.queries.ports.organization_document_reader import OrganizationDocumentReader
from app.modules.organizations.core.queries.ports.organization_reader import OrganizationReader
from app.modules.organizations.core.queries.ports.organization_search import OrganizationSearch
from app.modules.organizations.core.queries.ports.public_organization_profile_reader import (
    PublicOrganizationProfileReader,
)
from app.modules.organizations.core.queries.search_my_organizations import SearchMyOrganizations
from app.modules.organizations.main.config.settings import OrganizationSettings
from app.modules.organizations.outbound.adapters.elasticsearch_organization_search import (
    ElasticsearchOrganizationSearch,
)
from app.modules.organizations.outbound.adapters.elasticsearch_organization_search_index import (
    ElasticsearchOrganizationSearchIndex,
)
from app.modules.organizations.outbound.adapters.elasticsearch_organizations_index_rebuilder import (
    ElasticsearchOrganizationsIndexRebuilder,
)
from app.modules.organizations.outbound.adapters.postgres_organization_search_index import (
    PostgresOrganizationSearchIndex,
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


class OrganizationsWebProvider(Provider):
    """
    The web app's: every Organizations route, writes and reads, so the
    repository, the reader, the membership check and every use case.
    """

    scope = Scope.REQUEST

    # Ports
    organization_repository = provide(SqlaOrganizationRepository, provides=OrganizationRepository)
    membership_checker = provide(SqlaMembershipChecker, provides=MembershipChecker)
    organization_reader = provide(SqlaOrganizationReader, provides=OrganizationReader)
    # Organization-scoped authorization: every organization-scoped use case
    # calls its require_role() once.
    current_organization_service = provide(CurrentOrganizationService)

    # Commands
    create_organization = provide(CreateOrganization)
    accept_organization_invitation = provide(AcceptOrganizationInvitation)
    decline_organization_invitation = provide(DeclineOrganizationInvitation)
    remove_organization_member = provide(RemoveOrganizationMember)
    change_organization_member_role = provide(ChangeOrganizationMemberRole)
    delete_organization = provide(DeleteOrganization)
    update_organization = provide(UpdateOrganization)

    @provide
    def provide_invite_organization_member(
        self,
        current_organization_service: CurrentOrganizationService,
        user_finder: UserFinder,
        organization_repository: OrganizationRepository,
        utc_timer: UtcTimer,
        transaction_manager: TransactionManager,
        settings: OrganizationSettings,
        event_dispatcher: EventDispatcher,
    ) -> InviteOrganizationMember:
        # Hand-written: the invitation TTL is a plain int, which dishka can't
        # auto-wire from OrganizationSettings.
        return InviteOrganizationMember(
            current_organization_service=current_organization_service,
            user_finder=user_finder,
            organization_repository=organization_repository,
            utc_timer=utc_timer,
            transaction_manager=transaction_manager,
            invitation_ttl_days=settings.INVITATION_TTL_DAYS,
            event_dispatcher=event_dispatcher,
        )

    # An organization's images (docs/plans/12-file-storage.md, Step 8). FileStorage and
    # FileInspector come from shared's provider, which the web app lists.
    reorder_organization_images = provide(ReorderOrganizationImages)
    delete_organization_image = provide(DeleteOrganizationImage)

    @provide
    def provide_upload_organization_image(
        self,
        current_organization_service: CurrentOrganizationService,
        organization_repository: OrganizationRepository,
        file_storage: FileStorage,
        file_inspector: FileInspector,
        transaction_manager: TransactionManager,
        utc_timer: UtcTimer,
        file_limits: FileLimits,
        settings: OrganizationSettings,
    ) -> UploadOrganizationImage:
        # Hand-written: the two limits are plain ints. The image size is every owner's (FileLimits,
        # from shared's StorageSettings); the count is Organizations' own (Decision 37).
        return UploadOrganizationImage(
            current_organization_service=current_organization_service,
            organization_repository=organization_repository,
            file_storage=file_storage,
            file_inspector=file_inspector,
            transaction_manager=transaction_manager,
            utc_timer=utc_timer,
            max_image_bytes=file_limits.image_max_bytes,
            max_images=settings.IMAGES_MAX,
        )

    # An organization's documents (docs/plans/12-file-storage.md, Step 9): web only, like its
    # images, so neither a leaked API key nor the public API reaches them.
    organization_document_repository = provide(
        SqlaOrganizationDocumentRepository, provides=OrganizationDocumentRepository
    )
    organization_document_reader = provide(SqlaOrganizationDocumentReader, provides=OrganizationDocumentReader)
    delete_organization_document = provide(DeleteOrganizationDocument)
    list_organization_documents = provide(ListOrganizationDocuments)
    download_organization_document = provide(DownloadOrganizationDocument)

    @provide
    def provide_upload_organization_document(
        self,
        current_organization_service: CurrentOrganizationService,
        organization_repository: OrganizationRepository,
        organization_document_repository: OrganizationDocumentRepository,
        file_storage: FileStorage,
        file_inspector: FileInspector,
        transaction_manager: TransactionManager,
        utc_timer: UtcTimer,
        file_limits: FileLimits,
    ) -> UploadOrganizationDocument:
        # Hand-written: the two limits are plain ints, every owner's (FileLimits, from shared's
        # StorageSettings; Decisions 6 and 37).
        return UploadOrganizationDocument(
            current_organization_service=current_organization_service,
            organization_repository=organization_repository,
            organization_document_repository=organization_document_repository,
            file_storage=file_storage,
            file_inspector=file_inspector,
            transaction_manager=transaction_manager,
            utc_timer=utc_timer,
            max_document_bytes=file_limits.document_max_bytes,
            max_documents=file_limits.documents_max,
        )

    # Queries
    list_my_organizations = provide(ListMyOrganizations)
    list_my_invitations = provide(ListMyInvitations)
    list_organization_members = provide(ListOrganizationMembers)
    # The user's data export (docs/plans/17-security.md, Step 5b-2): web only, never the public
    # API, so a leaked API key can't pull everything kept about its user.
    export_my_memberships = provide(ExportMyMemberships)
    # The export's read (Decision 76): the same adapter as OrganizationReader, behind its own port.
    membership_export_reader = provide(SqlaOrganizationReader, provides=MembershipExportReader)
    # The emailed export (Step 5b-5): the POST's command, and its handler, which runs here, inline,
    # when CELERY_ENABLED=false (the worker builds it otherwise: OrganizationsWorkerProvider).
    request_membership_export_email = provide(RequestMembershipExportEmail)
    email_membership_export = provide(EmailMembershipExport)

    # Public profiles (docs/plans/18-public-profiles.md): web only. Changing who may see an
    # organization's profile (Step 4).
    change_organization_visibility = provide(ChangeOrganizationVisibility)
    # Reading a public organization (Steps 5 to 7): the same adapter as OrganizationReader, behind
    # its own port (Decision 12).
    public_organization_profile_reader = provide(SqlaOrganizationReader, provides=PublicOrganizationProfileReader)
    get_public_organization_profile = provide(GetPublicOrganizationProfile)
    # Its part in deleting an account (Step 5d; Decision 79), listed in main/module.py's
    # ACCOUNT_DELETION_PARTICIPANTS, which base's AccountDeletionProvider builds from here.
    account_deletion_participant = provide(SqlaAccountDeletionParticipant)
    # Organization search (docs/plans/11-search.md, Steps 6 and 10): web only, never the public API
    # (its "Deliberately out of scope").
    search_my_organizations = provide(SearchMyOrganizations)

    @provide
    def provide_organization_search(
        self,
        backend: SearchBackend,
        session: AsyncSession,
        client: AsyncElasticsearch,
    ) -> OrganizationSearch:
        # The same one setting as account search: base's SearchProvider makes the SearchBackend and
        # the shared Elasticsearch client from SEARCH_BACKEND and ELASTICSEARCH_*.
        if backend.is_elasticsearch:
            return ElasticsearchOrganizationSearch(client, session)
        return SqlaOrganizationSearch(session)

    # Keeping the organization index in step (docs/plans/11-search.md, Step 11): its handler runs
    # here, inline, when CELERY_ENABLED=false (the worker builds it otherwise).
    @provide
    def provide_organization_search_index(
        self,
        backend: SearchBackend,
        session: AsyncSession,
        client: AsyncElasticsearch,
    ) -> OrganizationSearchIndex:
        return _choose_organization_search_index(backend, session, client)

    sync_organization_search_index = provide(SyncOrganizationSearchIndex)

    # A deleted organization's files (docs/plans/12-file-storage.md, Step 10; Decision 18): its
    # handler runs here, inline, when Celery is off (the worker builds it otherwise).
    delete_organization_files = provide(DeleteOrganizationFiles)


def _choose_organization_search_index(
    backend: SearchBackend,
    session: AsyncSession,
    client: AsyncElasticsearch,
) -> OrganizationSearchIndex:
    """The same choice for the web app and the worker: on Postgres there's nothing to keep in step,
    since its own index goes with the row (Step 11)."""
    if backend.is_elasticsearch:
        return ElasticsearchOrganizationSearchIndex(client, session)
    return PostgresOrganizationSearchIndex()


class OrganizationsPublicApiProvider(Provider):
    """
    The public API's: its two read-only routes and what they need. No
    repository and no command: writes stay off the public API until API keys
    can be scoped (docs/plans/9-organizations.md, Step 15).
    """

    scope = Scope.REQUEST

    organization_reader = provide(SqlaOrganizationReader, provides=OrganizationReader)
    membership_checker = provide(SqlaMembershipChecker, provides=MembershipChecker)
    current_organization_service = provide(CurrentOrganizationService)
    list_my_organizations = provide(ListMyOrganizations)
    list_organization_members = provide(ListOrganizationMembers)


class OrganizationsCliProvider(Provider):
    """
    The CLI's (docs/plans/11-search.md, Step 12; Decision 20): its search index's rebuilder, which
    `search reindex` runs after base's own (main/module.py lists it in SEARCH_INDEX_REBUILDERS). The
    Elasticsearch client and the database session come from the CLI's base providers.
    """

    scope = Scope.REQUEST

    organizations_index_rebuilder = provide(ElasticsearchOrganizationsIndexRebuilder)


class OrganizationsWorkerProvider(Provider):
    """
    The Celery worker's (docs/plans/17-security.md, Step 5b-5): the emailed
    export's handler and the read it needs, so the worker can build the CSV
    when CELERY_ENABLED=true. The database session and the EmailSender come
    from the worker's base and shared providers.
    """

    scope = Scope.REQUEST

    membership_export_reader = provide(SqlaOrganizationReader, provides=MembershipExportReader)
    email_membership_export = provide(EmailMembershipExport)

    # Keeping the organization index in step when CELERY_ENABLED=true (docs/plans/11-search.md,
    # Step 11). The backend and the Elasticsearch client come from base's SearchBackendProvider.
    @provide
    def provide_organization_search_index(
        self,
        backend: SearchBackend,
        session: AsyncSession,
        client: AsyncElasticsearch,
    ) -> OrganizationSearchIndex:
        return _choose_organization_search_index(backend, session, client)

    sync_organization_search_index = provide(SyncOrganizationSearchIndex)

    # A deleted organization's files when CELERY_ENABLED=true (docs/plans/12-file-storage.md,
    # Step 10). FileStorage comes from shared's SharedStorageProvider, listed for the worker.
    delete_organization_files = provide(DeleteOrganizationFiles)
