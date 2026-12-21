import asyncio
import logging
from collections.abc import AsyncIterator, Iterator
from concurrent.futures import ThreadPoolExecutor
from typing import cast

from dishka import Provider, Scope, from_context, provide
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine
from starlette.requests import Request

from app.base.main.config.session_cookie import session_cookie_name
from app.base.main.config.settings import (
    CelerySettings,
    CookieSettings,
    JwtSettings,
    PasswordHasherSettings,
    PostgresSettings,
    SessionSettings,
    SqlaSettings,
)
from app.base.outbound.adapters.bcrypt_password_hasher import HasherSemaphore, HasherThreadPoolExecutor
from app.base.outbound.adapters.hybrid_event_dispatcher import CeleryEnabled
from app.base.outbound.auth_ctx.cookie_manager import CookieManager, CookieName
from app.base.outbound.auth_ctx.handlers.change_password import ChangePassword
from app.base.outbound.auth_ctx.handlers.log_in import LogIn
from app.base.outbound.auth_ctx.handlers.log_out import LogOut
from app.base.outbound.auth_ctx.handlers.sign_up import SignUp
from app.base.outbound.auth_ctx.handlers.update_own_profile import UpdateOwnProfile
from app.base.outbound.auth_ctx.jwt_processor import JwtProcessor
from app.base.outbound.auth_ctx.service import AuthService
from app.base.outbound.auth_ctx.sqla_transaction_manager import AuthSqlaTransactionManager
from app.base.outbound.auth_ctx.sqla_tx_storage import AuthSessionSqlaTxStorage
from app.base.outbound.auth_ctx.sqla_user_tx_storage import AuthSqlaUserTxStorage
from app.base.outbound.auth_ctx.types_ import AuthAsyncSession
from app.base.outbound.auth_ctx.utc_timer import AuthSessionUtcTimer

logger = logging.getLogger(__name__)


class HasherThreadPoolProvider(Provider):
    scope = Scope.APP

    @provide
    def provide_hasher_threadpool_executor(
        self,
        settings: PasswordHasherSettings,
    ) -> Iterator[HasherThreadPoolExecutor]:
        executor = HasherThreadPoolExecutor(
            ThreadPoolExecutor(
                max_workers=settings.MAX_THREADS,
                thread_name_prefix="bcrypt",
            )
        )
        yield executor
        logger.debug("Disposing hasher threadpool executor...")
        executor.shutdown(wait=True, cancel_futures=True)
        logger.debug("Hasher threadpool executor is disposed.")

    @provide
    def provide_hasher_semaphore(self, settings: PasswordHasherSettings) -> HasherSemaphore:
        return HasherSemaphore(asyncio.Semaphore(settings.MAX_THREADS))


class PersistenceSqlaProvider(Provider):
    @provide(scope=Scope.APP)
    async def provide_async_engine(
        self,
        postgres: PostgresSettings,
        sqla: SqlaSettings,
    ) -> AsyncIterator[AsyncEngine]:
        async_engine = create_async_engine(
            url=postgres.dsn,
            echo=sqla.ECHO,
            echo_pool=sqla.ECHO_POOL,
            pool_size=sqla.POOL_SIZE,
            max_overflow=sqla.MAX_OVERFLOW,
            # SQLA_CONNECT_TIMEOUT_S, default 5 (docs/plans/15-upstream-autumn-2026.md, Step 4).
            connect_args={"connect_timeout": sqla.CONNECT_TIMEOUT_S},
            pool_pre_ping=True,
        )
        # Host, port and database only: postgres.dsn includes the password,
        # which must never reach the logs (docs/plans/15-upstream-autumn-2026.md,
        # Step 4b; OWASP Logging Cheat Sheet).
        logger.debug("Async engine created for %s:%s/%s", postgres.HOST, postgres.PORT, postgres.DB)
        yield async_engine
        logger.debug("Disposing async engine...")
        await async_engine.dispose()
        logger.debug("Engine is disposed.")

    @provide(scope=Scope.APP)
    def provide_async_session_factory(
        self,
        engine: AsyncEngine,
    ) -> async_sessionmaker[AsyncSession]:
        async_session_factory = async_sessionmaker(
            bind=engine,
            class_=AsyncSession,
            autoflush=False,
            expire_on_commit=False,
        )
        logger.debug("Async session maker initialized.")
        return async_session_factory

    @provide(scope=Scope.REQUEST)
    async def provide_primary_async_session(
        self,
        async_session_factory: async_sessionmaker[AsyncSession],
    ) -> AsyncIterator[AsyncSession]:
        """Provides UoW (AsyncSession) for the primary context"""
        logger.debug("Starting primary async session...")
        async with async_session_factory() as session:
            logger.debug("Primary async session started.")
            yield session
            logger.debug("Closing primary async session...")
        logger.debug("Primary async session closed.")

    @provide(scope=Scope.REQUEST)
    async def provide_auth_async_session(
        self,
        async_session_factory: async_sessionmaker[AsyncSession],
    ) -> AsyncIterator[AuthAsyncSession]:
        """Provides UoW (AsyncSession) for the auth context."""
        logger.debug("Starting auth async session...")
        async with async_session_factory() as session:
            logger.debug("Auth async session started.")
            yield cast(AuthAsyncSession, session)
            logger.debug("Closing auth async session...")
        logger.debug("Auth async session closed.")


class AuthProvider(Provider):
    scope = Scope.REQUEST

    # Auth context
    auth_service = provide(AuthService)

    @provide(scope=Scope.APP)
    def provide_utc_auth_session_timer(
        self,
        settings: SessionSettings,
    ) -> AuthSessionUtcTimer:
        return AuthSessionUtcTimer(
            ttl=settings.ttl,
            refresh_threshold_ratio=settings.REFRESH_THRESHOLD_RATIO,
            # docs/plans/17-security.md, Step 2b; SEC.D2.AT.J1.A6.
            absolute_ttl=settings.absolute_ttl,
        )

    auth_session_tx_storage = provide(AuthSessionSqlaTxStorage)
    auth_tx_manager = provide(AuthSqlaTransactionManager)

    @provide(scope=Scope.APP)
    def provide_jwt_processor(
        self,
        settings: JwtSettings,
    ) -> JwtProcessor:
        return JwtProcessor(
            secret=settings.SECRET,
            algorithm=settings.ALGORITHM,
        )

    @provide(scope=Scope.APP)
    def provide_cookie_name(self, settings: CookieSettings) -> CookieName:
        # `__Host-` in front when the cookie is Secure (docs/plans/17-security.md, Decision 52),
        # the same name the cookie middleware sets, so the session code reads what was set.
        return CookieName(session_cookie_name(settings))

    cookie_manager = provide(CookieManager)

    auth_sqla_user_tx_storage = provide(AuthSqlaUserTxStorage)

    # Account handlers
    sign_up = provide(SignUp)
    log_in = provide(LogIn)
    change_password = provide(ChangePassword)
    log_out = provide(LogOut)
    # Profile editing (docs/plans/10-profile-editing.md, Step 6).
    update_own_profile = provide(UpdateOwnProfile)


class CeleryProvider(Provider):
    scope = Scope.APP

    # The web process no longer needs a real Celery connection at all:
    # HybridEventDispatcher stages "background" handlers into the
    # transactional outbox instead of publishing to Celery directly (see
    # docs/plans/4-transactional-outbox.md) -- only app.base.main.worker's own
    # celery_app (built independently via the same build_celery_app
    # factory) ever calls send_task()/apply_async() now.
    @provide
    def provide_celery_enabled(self, celery: CelerySettings) -> CeleryEnabled:
        return CeleryEnabled(celery.ENABLED)


class RequestProvider(Provider):
    request = from_context(provides=Request, scope=Scope.REQUEST)


def outbound_providers() -> tuple[Provider, ...]:
    return (
        HasherThreadPoolProvider(),
        PersistenceSqlaProvider(),
        AuthProvider(),
        RequestProvider(),
    )
