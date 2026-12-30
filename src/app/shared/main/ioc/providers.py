"""
shared's dishka provider (docs/plans/16-modular-monolith.md, Step 5 and "What goes
where"): base owns the EmailSender port, shared supplies the adapter, and base's
main/ binds the two by listing this provider for each entrypoint that sends email:
the web app, the CLI and the worker (the public API sends none). One class serves
all three, because the binding is the same at each.

File storage follows the same shape (docs/plans/12-file-storage.md, Decision 3): base owns the
FileStorage and FileInspector ports, and SharedStorageProvider supplies their adapters.
"""

from dishka import Provider, Scope, provide

from app.base.core.common.ports.email_sender import EmailSender
from app.base.core.common.ports.file_inspector import FileInspector
from app.base.core.common.ports.file_links import FileLinks
from app.base.core.common.ports.file_storage import FileLimits, FileStorage
from app.base.core.common.ports.public_file_reader import PublicFileReader
from app.shared.main.config.settings import EmailSettings, StorageSettings
from app.shared.outbound.adapters.console_email_sender import ConsoleEmailSender
from app.shared.outbound.adapters.local_disk_file_storage import LocalDiskFileStorage
from app.shared.outbound.adapters.pillow_file_inspector import PillowFileInspector
from app.shared.outbound.adapters.s3_compatible_file_storage import S3CompatibleFileStorage, make_s3_client
from app.shared.outbound.adapters.smtp_email_sender import SmtpEmailSender


class SharedEmailProvider(Provider):
    # One adapter for the whole process: built once, at start-up, from its settings.
    scope = Scope.APP

    @provide
    def provide_email_sender(self, settings: EmailSettings) -> EmailSender:
        # The console adapter writes each email to the log, for development; the
        # SMTP adapter sends it for real, through the configured mail server.
        if settings.USE_CONSOLE:
            return ConsoleEmailSender()
        return SmtpEmailSender(
            host=settings.SMTP_HOST,
            port=settings.SMTP_PORT,
            username=settings.SMTP_USERNAME,
            password=settings.SMTP_PASSWORD,
            from_email=settings.FROM_EMAIL,
            from_name=settings.FROM_NAME,
            use_tls=settings.SMTP_USE_TLS,
        )


class SharedStorageProvider(Provider):
    # One storage adapter and one inspector for the whole process, built at start-up.
    scope = Scope.APP

    @provide
    def provide_file_storage(self, settings: StorageSettings) -> FileStorage:
        # STORAGE_BACKEND chooses the adapter (plan 12, Step 11), as provide_email_sender chooses above.
        return _file_storage_for(settings)

    @provide
    def provide_file_inspector(self) -> FileInspector:
        return PillowFileInspector()

    @provide
    def provide_file_limits(self, settings: StorageSettings) -> FileLimits:
        # For a module's upload use cases, whose provider may not import shared (Decision 37).
        return FileLimits(
            image_max_bytes=settings.IMAGE_MAX_BYTES,
            document_max_bytes=settings.DOCUMENT_MAX_BYTES,
            documents_max=settings.DOCUMENTS_MAX,
        )

    @provide
    def provide_public_file_reader(self, settings: StorageSettings) -> PublicFileReader:
        # For the app's own /files/ route, on disk only (docs/plans/12-file-storage.md, Decision 35):
        # make_app mounts that route only with STORAGE_BACKEND=local, so on S3 nothing asks for this.
        # Web app only: this provider is not in the public API's list.
        return LocalDiskFileStorage(root=settings.LOCAL_ROOT)


class SharedFileLinksProvider(Provider):
    """
    The read-only FileLinks port alone (docs/plans/12-file-storage.md, Decision 34), for every app
    that shows a stored image's link: the web app and the public API. Apart from
    SharedStorageProvider so the public API gets links without any power to save or delete files
    (AGENTS.md Clause 11.4).
    """

    scope = Scope.APP

    @provide
    def provide_file_links(self, settings: StorageSettings) -> FileLinks:
        # The same adapter as the storage, chosen the same way, so a link always points where the
        # file is: the app's own /files/ route on disk, the public bucket's address on S3 or R2.
        return _file_storage_for(settings)


def _file_storage_for(settings: StorageSettings) -> LocalDiskFileStorage | S3CompatibleFileStorage:
    """
    The adapter STORAGE_BACKEND names (docs/plans/12-file-storage.md, Step 11): a folder on the
    server by default, or the one S3 adapter for "aws", "r2" and "s3-compatible" (Decisions 10 and
    41). Each provider builds its own: an S3 client is cheap, opens no connection until it's used, and
    is safe to share between threads (Decision 19).
    """
    if settings.BACKEND != "local":
        return S3CompatibleFileStorage(
            client=make_s3_client(
                endpoint_url=settings.S3_ENDPOINT_URL,
                # R2's region is always "auto" (https://developers.cloudflare.com/r2/api/s3/api/#bucket-region),
                # so a leftover AWS region can't break its signatures.
                region="auto" if settings.BACKEND == "r2" else settings.S3_REGION,
                access_key_id=settings.S3_ACCESS_KEY_ID,
                secret_access_key=settings.S3_SECRET_ACCESS_KEY,
            ),
            public_bucket=settings.S3_PUBLIC_BUCKET,
            private_bucket=settings.S3_PRIVATE_BUCKET,
            public_base_url=settings.S3_PUBLIC_BASE_URL,
            signed_url_ttl_s=settings.SIGNED_URL_TTL_S,
        )
    return LocalDiskFileStorage(root=settings.LOCAL_ROOT)
