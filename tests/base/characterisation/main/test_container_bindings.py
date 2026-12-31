"""
Characterisation tests for the four dishka containers (docs/plans/16-modular-monolith.md,
Step 0). They record which concrete class every binding resolves to today, in the web
app, the public API, the CLI and the worker. dishka lets a later provider silently
replace an earlier binding of the same type, so a restructuring step that registers a
provider twice, or in a different order, would change behaviour without any error; these
tests catch it. They also record the bindings a container must NOT have (for example no
organization writes on the public API). They are not a RED/GREEN cycle: they pin
existing behaviour and pass on their first run (O2: strict).

Framework plumbing (the SQLAlchemy engine and sessions, the bcrypt thread pool, NewTypes
such as CeleryEnabled) is left out: its class says nothing about our wiring. The event
handler registry (which handlers each event is delivered to) has its own test at the end
of this file.
"""

from collections.abc import Sequence
from typing import Any, Literal

import pytest
from dishka import AsyncContainer, make_async_container
from dishka.exceptions import NoFactoryError
from starlette.requests import Request

from app.base.core.commands.activate_user import ActivateUser
from app.base.core.commands.change_my_profile_visibility import ChangeMyProfileVisibility
from app.base.core.commands.create_user import CreateUser
from app.base.core.commands.deactivate_user import DeactivateUser
from app.base.core.commands.delete_my_document import DeleteMyDocument
from app.base.core.commands.delete_my_image import DeleteMyImage
from app.base.core.commands.grant_admin import GrantAdmin
from app.base.core.commands.issue_api_key import IssueApiKey
from app.base.core.commands.notifying_set_user_password import NotifyingSetUserPassword
from app.base.core.commands.ports.account_eraser import AccountEraser
from app.base.core.commands.ports.api_key_repository import ApiKeyRepository
from app.base.core.commands.ports.flusher import Flusher
from app.base.core.commands.ports.outbox_repository import OutboxRepository
from app.base.core.commands.ports.search_index_rebuilder import SearchIndexRebuilders
from app.base.core.commands.ports.transaction_manager import TransactionManager
from app.base.core.commands.ports.user_document_repository import UserDocumentRepository
from app.base.core.commands.ports.user_profile_visibility_repository import UserProfileVisibilityRepository
from app.base.core.commands.ports.user_tx_storage import UserTxStorage
from app.base.core.commands.ports.utc_timer import UtcTimer
from app.base.core.commands.rebuild_search_indexes import RebuildSearchIndexes
from app.base.core.commands.revoke_admin import RevokeAdmin
from app.base.core.commands.revoke_api_key import RevokeApiKey
from app.base.core.commands.set_user_password import SetUserPassword
from app.base.core.commands.update_user_profile import UpdateUserProfile
from app.base.core.commands.upload_my_document import UploadMyDocument
from app.base.core.commands.upload_my_image import UploadMyImage
from app.base.core.common.authorization.current_user_service import CurrentUserService
from app.base.core.common.authorization.ports import AuthzUserFinder
from app.base.core.common.events.account_deleted import AccountDeletedEvent
from app.base.core.common.events.domain_event import DomainEvent
from app.base.core.common.events.handlers.delete_account_files import DeleteAccountFiles
from app.base.core.common.events.handlers.sync_account_search_index import SyncAccountSearchIndex
from app.base.core.common.events.password_changed import PasswordChangedEvent
from app.base.core.common.events.password_reset_requested import PasswordResetRequestedEvent
from app.base.core.common.events.user_profile_updated import UserProfileUpdatedEvent
from app.base.core.common.events.user_registered import UserRegisteredEvent
from app.base.core.common.ports.access_revoker import AccessRevoker
from app.base.core.common.ports.account_deletion_participant import AccountDeletionParticipants
from app.base.core.common.ports.account_search_index import AccountSearchIndex
from app.base.core.common.ports.api_key_hasher import ApiKeyHasher
from app.base.core.common.ports.email_sender import EmailSender
from app.base.core.common.ports.event_dispatcher import EventDispatcher
from app.base.core.common.ports.event_handler import EventHandler
from app.base.core.common.ports.file_inspector import FileInspector
from app.base.core.common.ports.file_links import FileLinks
from app.base.core.common.ports.file_storage import FileStorage
from app.base.core.common.ports.identity_provider import IdentityProvider
from app.base.core.common.ports.password_hasher import PasswordHasher
from app.base.core.common.ports.public_file_reader import PublicFileReader
from app.base.core.common.ports.user_finder import UserFinder
from app.base.core.common.services.user import UserService
from app.base.core.queries.download_my_document import DownloadMyDocument
from app.base.core.queries.get_api_key_usage_stats import GetApiKeyUsageStats
from app.base.core.queries.get_own_profile import GetOwnProfile
from app.base.core.queries.get_public_user_profile import GetPublicUserProfile
from app.base.core.queries.list_api_keys import ListApiKeys
from app.base.core.queries.list_my_documents import ListMyDocuments
from app.base.core.queries.list_users import ListUsers
from app.base.core.queries.ports.api_key_reader import ApiKeyReader
from app.base.core.queries.ports.public_user_profile_reader import PublicUserProfileReader
from app.base.core.queries.ports.user_document_reader import UserDocumentReader
from app.base.core.queries.ports.user_reader import UserReader
from app.base.core.queries.ports.user_search import UserSearch
from app.base.core.queries.search_users import SearchUsers
from app.base.main.cli.access_revoker import CliAccessRevoker
from app.base.main.cli.identity_provider import CliPassword, CliUsername
from app.base.main.cli.provider import get_cli_providers
from app.base.main.cli.rate_limited_identity_provider import RateLimitedCliIdentityProvider
from app.base.main.config.settings import (
    AlertSettings,
    ApiKeySettings,
    AppSettings,
    CelerySettings,
    CookieSettings,
    ElasticsearchSettings,
    JwtSettings,
    PasswordHasherSettings,
    PasswordResetSettings,
    PostgresSettings,
    RateLimitSettings,
    RedisSettings,
    SearchSettings,
    SessionSettings,
    SqlaSettings,
)
from app.base.main.ioc.provider_registry import get_providers
from app.base.main.ioc.public_api import get_public_api_providers
from app.base.main.worker.provider import get_worker_providers
from app.base.outbound.adapters.api_key_access_revoker import ApiKeyAccessRevoker
from app.base.outbound.adapters.api_key_identity_provider import ApiKeyIdentityProvider
from app.base.outbound.adapters.auth_session_access_revoker import AuthSessionAccessRevoker
from app.base.outbound.adapters.auth_session_identity_provider import AuthSessionIdentityProvider
from app.base.outbound.adapters.bcrypt_password_hasher import BcryptPasswordHasher
from app.base.outbound.adapters.elasticsearch_accounts_index_rebuilder import ElasticsearchAccountsIndexRebuilder
from app.base.outbound.adapters.hmac_sha256_api_key_hasher import HmacSha256ApiKeyHasher
from app.base.outbound.adapters.hybrid_event_dispatcher import HybridEventDispatcher
from app.base.outbound.adapters.postgres_account_search_index import PostgresAccountSearchIndex
from app.base.outbound.adapters.sqla_account_eraser import SqlaAccountEraser
from app.base.outbound.adapters.sqla_api_key_reader import SqlaApiKeyReader
from app.base.outbound.adapters.sqla_api_key_repository import SqlaApiKeyRepository
from app.base.outbound.adapters.sqla_flusher import SqlaFlusher
from app.base.outbound.adapters.sqla_outbox_repository import SqlaOutboxRepository
from app.base.outbound.adapters.sqla_public_user_profile_reader import SqlaPublicUserProfileReader
from app.base.outbound.adapters.sqla_transaction_manager import SqlaTransactionManager
from app.base.outbound.adapters.sqla_user_document_reader import SqlaUserDocumentReader
from app.base.outbound.adapters.sqla_user_document_repository import SqlaUserDocumentRepository
from app.base.outbound.adapters.sqla_user_finder import SqlaUserFinder
from app.base.outbound.adapters.sqla_user_profile_visibility_repository import SqlaUserProfileVisibilityRepository
from app.base.outbound.adapters.sqla_user_reader import SqlaUserReader
from app.base.outbound.adapters.sqla_user_search import SqlaUserSearch
from app.base.outbound.adapters.sqla_user_tx_storage import SqlaUserTxStorage
from app.base.outbound.adapters.system_utc_timer import SystemUtcTimer
from app.base.outbound.auth_ctx.cookie_manager import CookieManager
from app.base.outbound.auth_ctx.handlers.change_password import ChangePassword
from app.base.outbound.auth_ctx.handlers.delete_my_account import DeleteMyAccount
from app.base.outbound.auth_ctx.handlers.log_in import LogIn
from app.base.outbound.auth_ctx.handlers.log_out import LogOut
from app.base.outbound.auth_ctx.handlers.notifying_change_password import NotifyingChangePassword
from app.base.outbound.auth_ctx.handlers.sign_up import SignUp
from app.base.outbound.auth_ctx.handlers.update_own_profile import UpdateOwnProfile
from app.base.outbound.auth_ctx.jwt_processor import JwtProcessor
from app.base.outbound.auth_ctx.service import AuthService
from app.base.outbound.auth_ctx.sqla_transaction_manager import AuthSqlaTransactionManager
from app.base.outbound.auth_ctx.sqla_tx_storage import AuthSessionSqlaTxStorage
from app.base.outbound.auth_ctx.sqla_user_tx_storage import AuthSqlaUserTxStorage
from app.base.outbound.auth_ctx.utc_timer import AuthSessionUtcTimer
from app.modules.notifications.core.common.events.handlers.send_account_deleted_email import (
    SendAccountDeletedEmail,
)
from app.modules.notifications.core.common.events.handlers.send_organization_invitation_email import (
    SendOrganizationInvitationEmail,
)
from app.modules.notifications.core.common.events.handlers.send_password_changed_email import (
    SendPasswordChangedEmail,
)
from app.modules.notifications.core.common.events.handlers.send_password_reset_email import SendPasswordResetEmail
from app.modules.notifications.core.common.events.handlers.send_welcome_email import SendWelcomeEmail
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
from app.modules.organizations.core.common.events.membership_export_requested import MembershipExportRequestedEvent
from app.modules.organizations.core.common.events.organization_created import OrganizationCreatedEvent
from app.modules.organizations.core.common.events.organization_deleted import OrganizationDeletedEvent
from app.modules.organizations.core.common.events.organization_invitation_created import (
    OrganizationInvitationCreatedEvent,
)
from app.modules.organizations.core.common.events.organization_updated import OrganizationUpdatedEvent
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
from app.shared.main.config.settings import EmailSettings, StorageSettings
from app.shared.outbound.adapters.console_email_sender import ConsoleEmailSender
from app.shared.outbound.adapters.local_disk_file_storage import LocalDiskFileStorage
from app.shared.outbound.adapters.pillow_file_inspector import PillowFileInspector
from app.shared.outbound.adapters.smtp_email_sender import SmtpEmailSender

# The four processes this codebase runs, each with its own container (plan 8).
Entrypoint = Literal["web", "public_api", "cli", "worker"]

# Every settings class is passed in literally, so a developer's .env can't change what
# a container resolves. Only the values that have no default are filled in; no
# connection is opened, because building an engine or a session never connects.
_POSTGRES = PostgresSettings(DB="db", HOST="host", PORT=5432, USER="user", PASSWORD="password")
_PASSWORD_HASHER = PasswordHasherSettings(PEPPER="p" * 32)
_SQLA = SqlaSettings()


def _make_container(entrypoint: Entrypoint, email_settings: EmailSettings) -> AsyncContainer:
    # Each branch uses the same provider list as the real entrypoint, and the same
    # context keys it passes (make_app in src/app/base/main/run.py, make_public_api_app in
    # src/app/base/main/run_public_api.py, build_cli_container and build_worker_container),
    # with literal values instead of the loaders.
    match entrypoint:
        case "web":
            return make_async_container(
                *get_providers(),
                context={
                    AppSettings: AppSettings(),
                    PostgresSettings: _POSTGRES,
                    SqlaSettings: _SQLA,
                    PasswordHasherSettings: _PASSWORD_HASHER,
                    JwtSettings: JwtSettings(SECRET="s" * 32),
                    SessionSettings: SessionSettings(),
                    CookieSettings: CookieSettings(),
                    EmailSettings: email_settings,
                    RedisSettings: RedisSettings(),
                    CelerySettings: CelerySettings(),
                    AlertSettings: AlertSettings(),
                    OrganizationSettings: OrganizationSettings(),
                    RateLimitSettings: RateLimitSettings(),
                    # The password reset (docs/plans/17-security.md, Step 4b).
                    PasswordResetSettings: PasswordResetSettings(),
                    # Search, added deliberately by docs/plans/11-search.md, Steps 8 and 10.
                    SearchSettings: SearchSettings(),
                    ElasticsearchSettings: ElasticsearchSettings(),
                    # File storage, added deliberately by docs/plans/12-file-storage.md, Step 6.
                    StorageSettings: StorageSettings(),
                },
            )
        case "public_api":
            return make_async_container(
                *get_public_api_providers(),
                context={
                    PasswordHasherSettings: _PASSWORD_HASHER,
                    PostgresSettings: _POSTGRES,
                    SqlaSettings: _SQLA,
                    ApiKeySettings: ApiKeySettings(),
                    # The login limits on the route that issues an API key, and where their counts
                    # are kept (docs/plans/17-security.md, Decisions 61 and 62).
                    RateLimitSettings: RateLimitSettings(),
                    RedisSettings: RedisSettings(),
                    # Where stored files' links point, for the profile's picture, added deliberately
                    # by docs/plans/12-file-storage.md, Decision 34.
                    StorageSettings: StorageSettings(),
                },
            )
        case "cli":
            return make_async_container(
                *get_cli_providers(),
                context={
                    CliUsername: CliUsername("cli-user"),
                    CliPassword: CliPassword("cli-password"),
                    PostgresSettings: _POSTGRES,
                    SqlaSettings: _SQLA,
                    PasswordHasherSettings: _PASSWORD_HASHER,
                    EmailSettings: email_settings,
                    CelerySettings: CelerySettings(),
                    RateLimitSettings: RateLimitSettings(),
                    # As main/cli/container.py passes it: where the Redis store connects when
                    # RATE_LIMIT_STORE=redis (docs/plans/17-security.md, Step 1k).
                    RedisSettings: RedisSettings(),
                    # Search, added deliberately by docs/plans/11-search.md, Step 11: a CLI
                    # sign-up keeps the account index in step.
                    SearchSettings: SearchSettings(),
                    ElasticsearchSettings: ElasticsearchSettings(),
                },
            )
        case "worker":
            return make_async_container(
                *get_worker_providers(),
                context={
                    PostgresSettings: _POSTGRES,
                    SqlaSettings: _SQLA,
                    PasswordHasherSettings: _PASSWORD_HASHER,
                    EmailSettings: email_settings,
                    # Search, added deliberately by docs/plans/11-search.md, Step 11: the
                    # index handlers run in the worker when Celery is on.
                    SearchSettings: SearchSettings(),
                    ElasticsearchSettings: ElasticsearchSettings(),
                    # File storage, added deliberately by docs/plans/12-file-storage.md, Step 10:
                    # a deleted owner's files are deleted here when Celery is on.
                    StorageSettings: StorageSettings(),
                },
            )


async def _resolve(entrypoint: Entrypoint, key: type[Any], email_settings: EmailSettings | None = None) -> Any:
    # Builds a fresh container, resolves one binding inside a REQUEST scope (as a real
    # request, CLI command or Celery task would), then closes the container so its
    # APP-scoped resources, such as the bcrypt thread pool, shut down.
    container = _make_container(entrypoint, email_settings or EmailSettings())
    # The web app and the public API read the current HTTP request (the session cookie,
    # the X-API-Key header), so their REQUEST scope needs one. CookieManager and
    # ApiKeyIdentityProvider only store it, so an empty request is enough.
    context = {Request: Request({"type": "http"})} if entrypoint in {"web", "public_api"} else None
    try:
        async with container(context=context) as request_container:
            return await request_container.get(key)
    finally:
        await container.close()


# (entrypoint, what is asked for, the exact class it resolves to today). A port (a
# Protocol) maps to the adapter bound to it; a class bound by itself maps to itself.
BINDINGS: list[tuple[Entrypoint, type[Any], type[Any]]] = [
    # The web app: CoreProvider (src/app/base/main/ioc/core.py) and AuthProvider
    # (src/app/base/main/ioc/outbound.py).
    ("web", PasswordHasher, BcryptPasswordHasher),
    ("web", IdentityProvider, AuthSessionIdentityProvider),
    ("web", AuthzUserFinder, SqlaUserTxStorage),
    ("web", AccessRevoker, AuthSessionAccessRevoker),
    ("web", UtcTimer, SystemUtcTimer),
    ("web", UserTxStorage, SqlaUserTxStorage),
    ("web", Flusher, SqlaFlusher),
    ("web", TransactionManager, SqlaTransactionManager),
    ("web", OutboxRepository, SqlaOutboxRepository),
    ("web", UserReader, SqlaUserReader),
    ("web", OrganizationRepository, SqlaOrganizationRepository),
    ("web", MembershipChecker, SqlaMembershipChecker),
    ("web", UserFinder, SqlaUserFinder),
    ("web", OrganizationReader, SqlaOrganizationReader),
    ("web", EventDispatcher, HybridEventDispatcher),
    ("web", UserService, UserService),
    ("web", CurrentUserService, CurrentUserService),
    ("web", CurrentOrganizationService, CurrentOrganizationService),
    ("web", CreateUser, CreateUser),
    ("web", SetUserPassword, SetUserPassword),
    ("web", GrantAdmin, GrantAdmin),
    ("web", RevokeAdmin, RevokeAdmin),
    ("web", ActivateUser, ActivateUser),
    ("web", DeactivateUser, DeactivateUser),
    ("web", UpdateUserProfile, UpdateUserProfile),
    ("web", CreateOrganization, CreateOrganization),
    ("web", AcceptOrganizationInvitation, AcceptOrganizationInvitation),
    ("web", DeclineOrganizationInvitation, DeclineOrganizationInvitation),
    ("web", RemoveOrganizationMember, RemoveOrganizationMember),
    ("web", ChangeOrganizationMemberRole, ChangeOrganizationMemberRole),
    ("web", DeleteOrganization, DeleteOrganization),
    ("web", UpdateOrganization, UpdateOrganization),
    ("web", InviteOrganizationMember, InviteOrganizationMember),
    ("web", ListUsers, ListUsers),
    # Search, added deliberately by docs/plans/11-search.md, Steps 4, 6 and 10: Postgres by default.
    ("web", UserSearch, SqlaUserSearch),
    ("web", SearchUsers, SearchUsers),
    ("web", OrganizationSearch, SqlaOrganizationSearch),
    ("web", SearchMyOrganizations, SearchMyOrganizations),
    ("web", GetOwnProfile, GetOwnProfile),
    ("web", ListMyOrganizations, ListMyOrganizations),
    ("web", ListMyInvitations, ListMyInvitations),
    ("web", ListOrganizationMembers, ListOrganizationMembers),
    # The user's data export, added deliberately by docs/plans/17-security.md, Step 5b-2.
    ("web", ExportMyMemberships, ExportMyMemberships),
    # Its read, a port of its own in Organizations' core/common (Step 5b-5; Decision 76).
    ("web", MembershipExportReader, SqlaOrganizationReader),
    # The emailed export (Step 5b-5): the POST's command, and its handler, which runs inline here
    # when Celery is off.
    ("web", RequestMembershipExportEmail, RequestMembershipExportEmail),
    ("web", EmailMembershipExport, EmailMembershipExport),
    # Deleting my account (Step 5d; Decisions 79 and 80): the use case, base's eraser, and
    # Organizations' participant, which AccountDeletionParticipants collects.
    ("web", DeleteMyAccount, DeleteMyAccount),
    ("web", AccountEraser, SqlaAccountEraser),
    ("web", SqlaAccountDeletionParticipant, SqlaAccountDeletionParticipant),
    ("web", SendWelcomeEmail, SendWelcomeEmail),
    ("web", SendOrganizationInvitationEmail, SendOrganizationInvitationEmail),
    # The password reset's email, added deliberately by docs/plans/17-security.md, Step 4b.
    ("web", SendPasswordResetEmail, SendPasswordResetEmail),
    # "Your password was changed", added deliberately by Step 4h (Decision 71).
    ("web", SendPasswordChangedEmail, SendPasswordChangedEmail),
    # The account-deleted email (Step 5d; Decision 80).
    ("web", SendAccountDeletedEmail, SendAccountDeletedEmail),
    # Keeping the search indexes in step, added deliberately by docs/plans/11-search.md, Step 11:
    # on the default Postgres backend, the adapters that have nothing to do.
    ("web", AccountSearchIndex, PostgresAccountSearchIndex),
    ("web", SyncAccountSearchIndex, SyncAccountSearchIndex),
    ("web", OrganizationSearchIndex, PostgresOrganizationSearchIndex),
    ("web", SyncOrganizationSearchIndex, SyncOrganizationSearchIndex),
    # The wrappers that queue it after the original commands (Step 4h; Decision 71).
    ("web", NotifyingChangePassword, NotifyingChangePassword),
    ("web", NotifyingSetUserPassword, NotifyingSetUserPassword),
    ("web", AuthService, AuthService),
    # Public profiles, added deliberately by docs/plans/18-public-profiles.md, Steps 4, 7, 10 and
    # 13: base's choice and read beside the original author's User, and Organizations' read on its
    # existing reader (Decision 12).
    ("web", UserProfileVisibilityRepository, SqlaUserProfileVisibilityRepository),
    ("web", ChangeMyProfileVisibility, ChangeMyProfileVisibility),
    ("web", PublicUserProfileReader, SqlaPublicUserProfileReader),
    ("web", GetPublicUserProfile, GetPublicUserProfile),
    ("web", ChangeOrganizationVisibility, ChangeOrganizationVisibility),
    ("web", PublicOrganizationProfileReader, SqlaOrganizationReader),
    ("web", GetPublicOrganizationProfile, GetPublicOrganizationProfile),
    ("web", AuthSessionUtcTimer, AuthSessionUtcTimer),
    ("web", AuthSessionSqlaTxStorage, AuthSessionSqlaTxStorage),
    ("web", AuthSqlaTransactionManager, AuthSqlaTransactionManager),
    ("web", JwtProcessor, JwtProcessor),
    ("web", CookieManager, CookieManager),
    ("web", AuthSqlaUserTxStorage, AuthSqlaUserTxStorage),
    ("web", SignUp, SignUp),
    ("web", LogIn, LogIn),
    ("web", ChangePassword, ChangePassword),
    ("web", LogOut, LogOut),
    ("web", UpdateOwnProfile, UpdateOwnProfile),
    # A user's private documents, added deliberately by docs/plans/12-file-storage.md, Step 6: the
    # disk adapter by default, the Pillow inspector, and the documents' adapters and use cases.
    ("web", FileStorage, LocalDiskFileStorage),
    ("web", FileInspector, PillowFileInspector),
    ("web", UserDocumentRepository, SqlaUserDocumentRepository),
    ("web", UserDocumentReader, SqlaUserDocumentReader),
    ("web", UploadMyDocument, UploadMyDocument),
    ("web", DeleteMyDocument, DeleteMyDocument),
    ("web", ListMyDocuments, ListMyDocuments),
    ("web", DownloadMyDocument, DownloadMyDocument),
    # The read-only image links (docs/plans/12-file-storage.md, Decision 34): the disk adapter.
    ("web", FileLinks, LocalDiskFileStorage),
    # My profile picture's use cases (Step 7).
    ("web", UploadMyImage, UploadMyImage),
    ("web", DeleteMyImage, DeleteMyImage),
    # The /files/ route's public-only reader (Decision 35): the disk adapter.
    ("web", PublicFileReader, LocalDiskFileStorage),
    # An organization's images (Step 8): the three use cases, Organizations' provider.
    ("web", UploadOrganizationImage, UploadOrganizationImage),
    ("web", ReorderOrganizationImages, ReorderOrganizationImages),
    ("web", DeleteOrganizationImage, DeleteOrganizationImage),
    # An organization's documents (Step 9): their adapters and four use cases, Organizations' provider.
    ("web", OrganizationDocumentRepository, SqlaOrganizationDocumentRepository),
    ("web", OrganizationDocumentReader, SqlaOrganizationDocumentReader),
    ("web", UploadOrganizationDocument, UploadOrganizationDocument),
    ("web", DeleteOrganizationDocument, DeleteOrganizationDocument),
    ("web", ListOrganizationDocuments, ListOrganizationDocuments),
    ("web", DownloadOrganizationDocument, DownloadOrganizationDocument),
    # Files leave with their owner (Step 10): the two handlers, inline here when Celery is off.
    ("web", DeleteAccountFiles, DeleteAccountFiles),
    ("web", DeleteOrganizationFiles, DeleteOrganizationFiles),
    # The public API: PublicApiProvider (src/app/base/main/ioc/public_api.py).
    ("public_api", PasswordHasher, BcryptPasswordHasher),
    ("public_api", IdentityProvider, ApiKeyIdentityProvider),
    ("public_api", AccessRevoker, ApiKeyAccessRevoker),
    ("public_api", AuthzUserFinder, SqlaUserTxStorage),
    ("public_api", UserFinder, SqlaUserFinder),
    ("public_api", UtcTimer, SystemUtcTimer),
    ("public_api", TransactionManager, SqlaTransactionManager),
    ("public_api", ApiKeyRepository, SqlaApiKeyRepository),
    ("public_api", ApiKeyReader, SqlaApiKeyReader),
    ("public_api", ApiKeyHasher, HmacSha256ApiKeyHasher),
    ("public_api", OrganizationReader, SqlaOrganizationReader),
    ("public_api", MembershipChecker, SqlaMembershipChecker),
    ("public_api", UserService, UserService),
    ("public_api", CurrentUserService, CurrentUserService),
    ("public_api", CurrentOrganizationService, CurrentOrganizationService),
    ("public_api", IssueApiKey, IssueApiKey),
    ("public_api", RevokeApiKey, RevokeApiKey),
    ("public_api", ListApiKeys, ListApiKeys),
    ("public_api", GetApiKeyUsageStats, GetApiKeyUsageStats),
    ("public_api", GetOwnProfile, GetOwnProfile),
    # The profile's picture links, and nothing more of file storage (Decision 34; FileStorage stays
    # absent below).
    ("public_api", FileLinks, LocalDiskFileStorage),
    ("public_api", ListMyOrganizations, ListMyOrganizations),
    ("public_api", ListOrganizationMembers, ListOrganizationMembers),
    # The CLI: CliProvider (src/app/base/main/cli/provider.py).
    ("cli", PasswordHasher, BcryptPasswordHasher),
    # The CLI login's limit per username wraps CliIdentityProvider (docs/plans/17-security.md, Step 1e).
    ("cli", IdentityProvider, RateLimitedCliIdentityProvider),
    ("cli", UserFinder, SqlaUserFinder),
    ("cli", AuthzUserFinder, SqlaUserTxStorage),
    ("cli", AccessRevoker, CliAccessRevoker),
    ("cli", UtcTimer, SystemUtcTimer),
    ("cli", UserTxStorage, SqlaUserTxStorage),
    ("cli", Flusher, SqlaFlusher),
    ("cli", TransactionManager, SqlaTransactionManager),
    ("cli", OutboxRepository, SqlaOutboxRepository),
    ("cli", UserReader, SqlaUserReader),
    ("cli", EventDispatcher, HybridEventDispatcher),
    ("cli", UserService, UserService),
    ("cli", CurrentUserService, CurrentUserService),
    ("cli", AuthSessionSqlaTxStorage, AuthSessionSqlaTxStorage),
    ("cli", AuthSqlaTransactionManager, AuthSqlaTransactionManager),
    ("cli", CreateUser, CreateUser),
    ("cli", SetUserPassword, SetUserPassword),
    ("cli", GrantAdmin, GrantAdmin),
    ("cli", RevokeAdmin, RevokeAdmin),
    ("cli", ActivateUser, ActivateUser),
    ("cli", DeactivateUser, DeactivateUser),
    ("cli", ListUsers, ListUsers),
    ("cli", SendWelcomeEmail, SendWelcomeEmail),
    ("cli", SendPasswordChangedEmail, SendPasswordChangedEmail),
    ("cli", NotifyingSetUserPassword, NotifyingSetUserPassword),
    # A CLI sign-up keeps the account index in step (docs/plans/11-search.md, Step 11).
    ("cli", AccountSearchIndex, PostgresAccountSearchIndex),
    ("cli", SyncAccountSearchIndex, SyncAccountSearchIndex),
    # `search reindex` (Step 12; Decision 20): its use case, and each index's rebuilder, base's and
    # Organizations' (which SearchIndexRebuilders lists only on Elasticsearch).
    ("cli", RebuildSearchIndexes, RebuildSearchIndexes),
    ("cli", ElasticsearchAccountsIndexRebuilder, ElasticsearchAccountsIndexRebuilder),
    ("cli", ElasticsearchOrganizationsIndexRebuilder, ElasticsearchOrganizationsIndexRebuilder),
    # The worker: WorkerProvider (src/app/base/main/worker/provider.py). The outbox
    # repository is bound by its own class there, not by the OutboxRepository port.
    ("worker", SendWelcomeEmail, SendWelcomeEmail),
    ("worker", SendOrganizationInvitationEmail, SendOrganizationInvitationEmail),
    ("worker", SendPasswordResetEmail, SendPasswordResetEmail),
    ("worker", SendPasswordChangedEmail, SendPasswordChangedEmail),
    ("worker", SendAccountDeletedEmail, SendAccountDeletedEmail),
    # The emailed export's handler and its read, when the Celery worker builds it (Step 5b-5).
    ("worker", EmailMembershipExport, EmailMembershipExport),
    ("worker", MembershipExportReader, SqlaOrganizationReader),
    ("worker", SqlaOutboxRepository, SqlaOutboxRepository),
    # The search index handlers, when the Celery worker builds them (docs/plans/11-search.md,
    # Step 11).
    ("worker", AccountSearchIndex, PostgresAccountSearchIndex),
    ("worker", SyncAccountSearchIndex, SyncAccountSearchIndex),
    ("worker", OrganizationSearchIndex, PostgresOrganizationSearchIndex),
    ("worker", SyncOrganizationSearchIndex, SyncOrganizationSearchIndex),
    # Files leave with their owner when Celery is on (docs/plans/12-file-storage.md, Step 10): the
    # two handlers, and the disk adapter they delete through.
    ("worker", DeleteAccountFiles, DeleteAccountFiles),
    ("worker", DeleteOrganizationFiles, DeleteOrganizationFiles),
    ("worker", FileStorage, LocalDiskFileStorage),
]

# (entrypoint, what must not be resolvable there); the reasons are in the comments.
ABSENT: list[tuple[Entrypoint, type[Any]]] = [
    # Organization writes stay off the public API until API keys can be scoped
    # (docs/plans/9-organizations.md, Step 15), and none of its interactors raise
    # domain events, so it has no dispatcher and no email sender.
    ("public_api", OrganizationRepository),
    ("public_api", EventDispatcher),
    ("public_api", EmailSender),
    # A data export is cookie-only (docs/plans/17-security.md, Step 5b-2): a leaked API key
    # must not be able to pull everything kept about its user (AGENTS.md 3.5).
    ("public_api", ExportMyMemberships),
    ("public_api", RequestMembershipExportEmail),
    # Deleting an account needs the session's password, never an API key (Step 5d; AGENTS.md 3.5).
    ("public_api", DeleteMyAccount),
    # Files are private API only (docs/plans/12-file-storage.md, "Who may do what").
    ("public_api", FileStorage),
    ("public_api", UploadMyDocument),
    ("public_api", UploadMyImage),
    # The /files/ route is the web app's only (Decision 35).
    ("public_api", PublicFileReader),
    # Organization image writes, like every organization write, stay off the public API.
    ("public_api", UploadOrganizationImage),
    # So do an organization's documents, reads included: files are private API only (Step 9).
    ("public_api", UploadOrganizationDocument),
    ("public_api", DownloadOrganizationDocument),
    # Public profiles are the web app's only (docs/plans/18-public-profiles.md, Decision 1): an API
    # key can't change who sees a profile, and a visitor needs no key.
    ("public_api", ChangeMyProfileVisibility),
    ("public_api", ChangeOrganizationVisibility),
    ("public_api", GetPublicUserProfile),
    ("public_api", GetPublicOrganizationProfile),
    # The CLI manages users only, and subscribes only the welcome email.
    ("cli", OrganizationRepository),
    ("cli", SendOrganizationInvitationEmail),
    # The worker only runs handlers it resolves by dotted path; it never dispatches
    # events and never knows who is calling.
    ("worker", EventDispatcher),
    ("worker", IdentityProvider),
]

# The email sender is chosen from EmailSettings.USE_CONSOLE in every container that has
# one, so both branches are pinned (Step 5 moves these bindings into src/app/shared/).
EMAIL_SENDERS: list[tuple[Entrypoint, bool, type[EmailSender]]] = [
    (entrypoint, use_console, ConsoleEmailSender if use_console else SmtpEmailSender)
    for entrypoint in ("web", "cli", "worker")
    for use_console in (True, False)
]


@pytest.mark.parametrize(
    ("entrypoint", "key", "expected"),
    [pytest.param(*binding, id=f"{binding[0]}-{binding[1].__name__}") for binding in BINDINGS],
)
async def test_each_binding_resolves_to_the_class_bound_today(
    entrypoint: Entrypoint,
    key: type[Any],
    expected: type[Any],
) -> None:
    resolved = await _resolve(entrypoint, key)

    # `type(...) is`, not isinstance: a subclass swapped in is a change too.
    assert type(resolved) is expected


@pytest.mark.parametrize(
    ("entrypoint", "key"),
    [pytest.param(*absent, id=f"{absent[0]}-{absent[1].__name__}") for absent in ABSENT],
)
async def test_a_binding_the_container_must_not_have_is_absent(entrypoint: Entrypoint, key: type[Any]) -> None:
    with pytest.raises(NoFactoryError):
        await _resolve(entrypoint, key)


@pytest.mark.parametrize(
    ("entrypoint", "use_console", "expected"),
    [pytest.param(*sender, id=f"{sender[0]}-use_console_{sender[1]}") for sender in EMAIL_SENDERS],
)
async def test_the_email_sender_follows_use_console(
    entrypoint: Entrypoint,
    use_console: bool,
    expected: type[EmailSender],
) -> None:
    resolved = await _resolve(entrypoint, EmailSender, EmailSettings(USE_CONSOLE=use_console))

    assert type(resolved) is expected


# The pub/sub registry HybridEventDispatcher reads: each event type, and the handlers
# it is delivered to. Written out by hand today in CoreProvider.provide_handler_registry
# and CliProvider.provide_handler_registry; Step 3 builds it from the module registry.
HandlerRegistry = dict[type[DomainEvent], Sequence[EventHandler[Any]]]

# (entrypoint, the subscriptions it has today). A list of pairs rather than a dict, so
# the order of the events and of each event's handlers is pinned too: handlers run in
# list order.
SUBSCRIPTIONS: list[tuple[Entrypoint, list[tuple[type[DomainEvent], list[type[EventHandler[Any]]]]]]] = [
    (
        "web",
        [
            # Base's own subscriptions come first, then the units' in registration order
            # (docs/plans/11-search.md, Step 11; Decision 19): the account index is kept in step.
            (UserRegisteredEvent, [SyncAccountSearchIndex, SendWelcomeEmail]),
            (UserProfileUpdatedEvent, [SyncAccountSearchIndex]),
            # A deleted account's files leave storage too (docs/plans/12-file-storage.md, Step 10).
            (AccountDeletedEvent, [SyncAccountSearchIndex, DeleteAccountFiles, SendAccountDeletedEmail]),
            # Organizations is registered before Notifications, so its subscriptions come next
            # (docs/plans/17-security.md, Step 5b-5), the organization index's among them.
            (MembershipExportRequestedEvent, [EmailMembershipExport]),
            (OrganizationCreatedEvent, [SyncOrganizationSearchIndex]),
            (OrganizationUpdatedEvent, [SyncOrganizationSearchIndex]),
            (OrganizationDeletedEvent, [SyncOrganizationSearchIndex, DeleteOrganizationFiles]),
            (OrganizationInvitationCreatedEvent, [SendOrganizationInvitationEmail]),
            (PasswordResetRequestedEvent, [SendPasswordResetEmail]),
            (PasswordChangedEvent, [SendPasswordChangedEmail]),
        ],
    ),
    # The CLI can create users and set their passwords, but not invite anyone to an organization;
    # a user it creates goes into the account index (Step 11).
    (
        "cli",
        [
            (UserRegisteredEvent, [SyncAccountSearchIndex, SendWelcomeEmail]),
            (PasswordChangedEvent, [SendPasswordChangedEmail]),
        ],
    ),
]


@pytest.mark.parametrize(
    ("entrypoint", "expected"),
    [pytest.param(*subscriptions, id=subscriptions[0]) for subscriptions in SUBSCRIPTIONS],
)
async def test_the_event_subscriptions_are_todays(
    entrypoint: Entrypoint,
    expected: list[tuple[type[DomainEvent], list[type[EventHandler[Any]]]]],
) -> None:
    registry = await _resolve(entrypoint, HandlerRegistry)

    subscriptions = [(event_type, [type(handler) for handler in handlers]) for event_type, handlers in registry.items()]
    assert subscriptions == expected


# The public API raises no domain events, and the worker resolves each handler by its
# dotted path (src/app/base/main/worker/tasks.py) instead of through a registry.
@pytest.mark.parametrize("entrypoint", ["public_api", "worker"])
async def test_an_entrypoint_without_events_has_no_handler_registry(entrypoint: Entrypoint) -> None:
    with pytest.raises(NoFactoryError):
        await _resolve(entrypoint, HandlerRegistry)


async def test_on_postgres_the_cli_has_no_search_index_to_rebuild() -> None:
    # SEARCH_BACKEND defaults to postgres, which keeps its own indexes with the rows, so
    # `search reindex` rebuilds nothing (docs/plans/11-search.md, Step 12). Its integration test
    # covers Elasticsearch, where it rebuilds base's index, then Organizations'.
    assert await _resolve("cli", SearchIndexRebuilders) == ()


async def test_the_web_apps_account_deletion_participants_are_todays() -> None:
    # Every registered unit's participants, built for the request (docs/plans/17-security.md,
    # Step 5d; Decision 79): today, Organizations' only.
    participants = await _resolve("web", AccountDeletionParticipants)

    assert [type(participant) for participant in participants] == [SqlaAccountDeletionParticipant]
