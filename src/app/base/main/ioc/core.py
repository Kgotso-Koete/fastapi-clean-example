from collections.abc import Sequence
from typing import Any

from dishka import AsyncContainer, Provider, Scope, provide

from app.base.core.commands.activate_user import ActivateUser
from app.base.core.commands.change_my_profile_visibility import ChangeMyProfileVisibility
from app.base.core.commands.create_user import CreateUser
from app.base.core.commands.deactivate_user import DeactivateUser
from app.base.core.commands.delete_my_document import DeleteMyDocument
from app.base.core.commands.delete_my_image import DeleteMyImage
from app.base.core.commands.grant_admin import GrantAdmin
from app.base.core.commands.ports.flusher import Flusher
from app.base.core.commands.ports.outbox_repository import OutboxRepository
from app.base.core.commands.ports.transaction_manager import TransactionManager
from app.base.core.commands.ports.user_document_repository import UserDocumentRepository
from app.base.core.commands.ports.user_profile_visibility_repository import UserProfileVisibilityRepository
from app.base.core.commands.ports.user_tx_storage import UserTxStorage
from app.base.core.commands.ports.utc_timer import UtcTimer
from app.base.core.commands.revoke_admin import RevokeAdmin
from app.base.core.commands.set_user_password import SetUserPassword
from app.base.core.commands.update_user_profile import UpdateUserProfile
from app.base.core.commands.upload_my_document import UploadMyDocument
from app.base.core.commands.upload_my_image import UploadMyImage
from app.base.core.common.authorization.current_user_service import CurrentUserService
from app.base.core.common.authorization.ports import AuthzUserFinder
from app.base.core.common.events.domain_event import DomainEvent
from app.base.core.common.events.handlers.delete_account_files import DeleteAccountFiles
from app.base.core.common.ports.access_revoker import AccessRevoker
from app.base.core.common.ports.event_dispatcher import EventDispatcher
from app.base.core.common.ports.event_handler import EventHandler
from app.base.core.common.ports.file_inspector import FileInspector
from app.base.core.common.ports.file_storage import FileStorage
from app.base.core.common.ports.identity_provider import IdentityProvider
from app.base.core.common.ports.password_hasher import PasswordHasher
from app.base.core.common.ports.user_finder import UserFinder
from app.base.core.common.services.user import UserService
from app.base.core.queries.download_my_document import DownloadMyDocument
from app.base.core.queries.get_own_profile import GetOwnProfile
from app.base.core.queries.get_public_user_profile import GetPublicUserProfile
from app.base.core.queries.list_my_documents import ListMyDocuments
from app.base.core.queries.list_users import ListUsers
from app.base.core.queries.ports.public_user_profile_reader import PublicUserProfileReader
from app.base.core.queries.ports.user_document_reader import UserDocumentReader
from app.base.core.queries.ports.user_reader import UserReader
from app.base.main.config.settings import PasswordHasherSettings
from app.base.main.modules import BASE_WEB_SUBSCRIPTIONS, UNITS, Unit, collect_subscriptions
from app.base.outbound.adapters.auth_session_access_revoker import AuthSessionAccessRevoker
from app.base.outbound.adapters.auth_session_identity_provider import AuthSessionIdentityProvider
from app.base.outbound.adapters.bcrypt_password_hasher import (
    BcryptPasswordHasher,
    HasherSemaphore,
    HasherThreadPoolExecutor,
)
from app.base.outbound.adapters.hybrid_event_dispatcher import HybridEventDispatcher
from app.base.outbound.adapters.sqla_flusher import SqlaFlusher
from app.base.outbound.adapters.sqla_outbox_repository import SqlaOutboxRepository
from app.base.outbound.adapters.sqla_public_user_profile_reader import SqlaPublicUserProfileReader
from app.base.outbound.adapters.sqla_transaction_manager import SqlaTransactionManager
from app.base.outbound.adapters.sqla_user_document_reader import SqlaUserDocumentReader
from app.base.outbound.adapters.sqla_user_document_repository import SqlaUserDocumentRepository
from app.base.outbound.adapters.sqla_user_finder import SqlaUserFinder
from app.base.outbound.adapters.sqla_user_profile_visibility_repository import SqlaUserProfileVisibilityRepository
from app.base.outbound.adapters.sqla_user_reader import SqlaUserReader
from app.base.outbound.adapters.sqla_user_tx_storage import SqlaUserTxStorage
from app.base.outbound.adapters.system_utc_timer import SystemUtcTimer
from app.shared.main.config.settings import StorageSettings


class CoreProvider(Provider):
    scope = Scope.REQUEST

    def __init__(self, units: Sequence[Unit] = UNITS) -> None:
        # The registered units this container is built with
        # (docs/plans/16-modular-monolith.md, "The registry"). get_providers passes
        # the same list it collects providers from, so the handler registry below
        # subscribes only handlers that are actually bound: an app built without
        # a unit (the feature-delete test) subscribes none of that unit's handlers.
        super().__init__()
        self._units = units

    # Services
    user_service = provide(UserService, scope=Scope.APP)
    current_user_service = provide(CurrentUserService)

    # Common Ports
    @provide(scope=Scope.APP)
    def provide_password_hasher(
        self,
        settings: PasswordHasherSettings,
        executor: HasherThreadPoolExecutor,
        semaphore: HasherSemaphore,
    ) -> PasswordHasher:
        return BcryptPasswordHasher(
            pepper=settings.PEPPER.encode(),
            work_factor=settings.WORK_FACTOR,
            executor=executor,
            semaphore=semaphore,
            semaphore_wait_timeout_s=settings.SEMAPHORE_WAIT_TIMEOUT_S,
        )

    identity_provider = provide(AuthSessionIdentityProvider, provides=IdentityProvider)
    authz_user_finder = provide(SqlaUserTxStorage, provides=AuthzUserFinder)
    access_revoker = provide(AuthSessionAccessRevoker, provides=AccessRevoker)

    # Commands Ports
    utc_timer = provide(SystemUtcTimer, provides=UtcTimer)
    user_tx_storage = provide(SqlaUserTxStorage, provides=UserTxStorage)
    flusher = provide(SqlaFlusher, provides=Flusher)
    tx_manager = provide(SqlaTransactionManager, provides=TransactionManager)
    outbox_repository = provide(SqlaOutboxRepository, provides=OutboxRepository)

    # Commands
    create_user = provide(CreateUser)
    set_user_password = provide(SetUserPassword)
    grant_admin = provide(GrantAdmin)
    revoke_admin = provide(RevokeAdmin)
    activate_user = provide(ActivateUser)
    deactivate_user = provide(DeactivateUser)
    # Profile editing (docs/plans/10-profile-editing.md, Step 6).
    update_user_profile = provide(UpdateUserProfile)

    # Query Ports
    user_reader = provide(SqlaUserReader, provides=UserReader)

    # Queries
    list_users = provide(ListUsers)
    # Entrypoint-agnostic -- also bound, unmodified, into PublicApiProvider.
    # The concrete proof CurrentUserService abstracts over identity
    # mechanism: same class, same logic, two transports.
    get_own_profile = provide(GetOwnProfile)

    # UserFinder: base's own port and adapter. Organizations' InviteOrganizationMember
    # needs it (its web provider, src/app/modules/organizations/main/ioc/providers.py),
    # so the web app binds it here, as the public API does for IssueApiKey.
    user_finder = provide(SqlaUserFinder, provides=UserFinder)

    # Event Ports
    # HybridEventDispatcher reads each handler's own DISPATCH_MODE (see the
    # EventHandler port) rather than a single app-wide setting -- so unlike
    # the old provide_event_dispatcher, there's no branching here: Dishka
    # resolves HybridEventDispatcher's constructor args (handler_registry
    # below, outbox_repository above, and CeleryEnabled from CeleryProvider
    # in main/ioc/outbound.py) by type on its own. It no longer needs the
    # Celery app object itself -- see docs/plans/4-transactional-outbox.md --
    # since it stages background handlers into the outbox instead of
    # publishing to Celery directly.
    event_dispatcher = provide(HybridEventDispatcher, provides=EventDispatcher)

    # A user's private documents (docs/plans/12-file-storage.md, Step 6; FIL.D3.US.J2.A1 to A4).
    # FileStorage and FileInspector come from shared's SharedStorageProvider.
    user_document_repository = provide(SqlaUserDocumentRepository, provides=UserDocumentRepository)
    user_document_reader = provide(SqlaUserDocumentReader, provides=UserDocumentReader)
    delete_my_document = provide(DeleteMyDocument)
    list_my_documents = provide(ListMyDocuments)
    download_my_document = provide(DownloadMyDocument)

    @provide
    def provide_upload_my_document(
        self,
        current_user_service: CurrentUserService,
        file_storage: FileStorage,
        file_inspector: FileInspector,
        user_document_repository: UserDocumentRepository,
        transaction_manager: TransactionManager,
        utc_timer: UtcTimer,
        settings: StorageSettings,
    ) -> UploadMyDocument:
        # The limits reach core as plain numbers: base's core may not read shared's settings.
        return UploadMyDocument(
            current_user_service=current_user_service,
            file_storage=file_storage,
            file_inspector=file_inspector,
            user_document_repository=user_document_repository,
            transaction_manager=transaction_manager,
            utc_timer=utc_timer,
            max_document_bytes=settings.DOCUMENT_MAX_BYTES,
            max_documents=settings.DOCUMENTS_MAX,
        )

    # My profile picture (docs/plans/12-file-storage.md, Step 7; FIL.D1.US.J1.A1, A3).
    delete_my_image = provide(DeleteMyImage)

    @provide
    def provide_upload_my_image(
        self,
        current_user_service: CurrentUserService,
        file_storage: FileStorage,
        file_inspector: FileInspector,
        transaction_manager: TransactionManager,
        utc_timer: UtcTimer,
        settings: StorageSettings,
    ) -> UploadMyImage:
        # The limit reaches core as a plain number: base's core may not read shared's settings.
        return UploadMyImage(
            current_user_service=current_user_service,
            file_storage=file_storage,
            file_inspector=file_inspector,
            transaction_manager=transaction_manager,
            utc_timer=utc_timer,
            max_image_bytes=settings.IMAGE_MAX_BYTES,
        )

    # A deleted account's files (docs/plans/12-file-storage.md, Step 10; Decision 18): its handler,
    # subscribed in BASE_WEB_SUBSCRIPTIONS, runs here inline when Celery is off.
    delete_account_files = provide(DeleteAccountFiles)

    # Public profiles (docs/plans/18-public-profiles.md): web only. A person's choice, kept beside
    # the original author's User (Step 10; Decisions 4 and 13).
    user_profile_visibility_repository = provide(
        SqlaUserProfileVisibilityRepository, provides=UserProfileVisibilityRepository
    )
    change_my_profile_visibility = provide(ChangeMyProfileVisibility)
    # Reading a public person (Steps 11 to 13; Decision 12).
    public_user_profile_reader = provide(SqlaPublicUserProfileReader, provides=PublicUserProfileReader)
    get_public_user_profile = provide(GetPublicUserProfile)

    @provide(scope=Scope.REQUEST)
    async def provide_handler_registry(
        self,
        container: AsyncContainer,
    ) -> dict[type[DomainEvent], Sequence[EventHandler[Any]]]:
        """
        Pub/Sub registry: maps event types to their subscriber handlers.
        To subscribe new code to an event, list the handler in its unit's
        main/module.py (WEB_SUBSCRIPTIONS); src/app/base/main/modules.py
        combines every registered unit's list.
        """
        # collect_subscriptions gives handler classes; dishka builds each
        # instance here, from this request's container, with its dependencies.
        # Base's own subscriptions come first (docs/plans/11-search.md,
        # Step 11; Decision 19), then every registered unit's.
        return {
            event_type: [await container.get(handler_type) for handler_type in handler_types]
            for event_type, handler_types in collect_subscriptions(
                (BASE_WEB_SUBSCRIPTIONS, *(unit.WEB_SUBSCRIPTIONS for unit in self._units))
            ).items()
        }
