from collections.abc import AsyncIterator, Iterator, Sequence
from pathlib import Path
from typing import Final, cast

import asgi_lifespan
import httpx2
import pytest
from celery import Celery
from dishka import Provider, Scope, provide
from fastapi import FastAPI
from redis.asyncio import Redis
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

import app.base.main.worker.tasks  # noqa: F401 -- side effect: registers dispatch_event_handler_task on _worker_celery_app below
from app.base.core.common.services.user import UserService
from app.base.main.config.loader import load_redis_settings
from app.base.main.config.settings import AppSettings, CelerySettings
from app.base.main.modules import UNITS, Unit
from app.base.main.run import make_app
from app.base.main.worker import (
    container as worker_container,
    loop_runtime,
)
from app.base.main.worker.celery_app import celery_app as _worker_celery_app
from app.base.outbound.persistence_sqla.registry import mapper_registry
from app.shared.main.config.settings import StorageSettings
from tests.base.integration.with_infra.csrf import follow_csrf_contract

LIFESPAN_MANAGER_STARTUP_TIMEOUT_S: Final[int] = 30


class _EagerCeleryProvider(Provider):
    """
    Test-only override for the web app's Celery dependency. In production,
    the web process (CeleryProvider) and the worker process each build
    their OWN independent Celery object, agreeing only on the broker URL
    and task-name contract -- but that means a task is only ever
    *registered* on the specific Celery object app.base.main.worker.tasks
    decorated it against. For a test to run the REAL task body (not just
    prove a message was published), HybridEventDispatcher's send_task()
    call needs to happen on THAT SAME object, with eager execution turned
    on, so it runs the task synchronously, in-process, with no broker
    round-trip needed.
    """

    scope = Scope.APP

    @provide
    def provide_celery_app(self) -> Celery:
        _worker_celery_app.conf.update(task_always_eager=True, task_eager_propagates=True)
        return _worker_celery_app


@pytest.fixture
def it_di_overrides() -> Sequence[Provider]:
    """
    Override in a test module to provide custom dependency overrides.
    Keep the same fixture signature.
    """
    return ()


@pytest.fixture
def it_units() -> Sequence[Unit]:
    """
    The registered units the test app is built with. Override in a test module
    to build the app with fewer (the feature-delete test). Keep the same signature.
    """
    return UNITS


@pytest.fixture
def it_storage_settings(tmp_path: Path) -> StorageSettings:
    """
    File storage for one test (docs/plans/12-file-storage.md, Step 6): files go to the test's own
    temporary folder, never the project's var/storage/, which the test stack mounts and the
    development stack uses. Override in a test module for other limits. Keep the same signature.
    """
    return StorageSettings(LOCAL_ROOT=tmp_path)


@pytest.fixture
def it_fastapi_app(
    it_di_overrides: Sequence[Provider],
    it_units: Sequence[Unit],
    it_storage_settings: StorageSettings,
) -> FastAPI:
    return make_app(
        _EagerCeleryProvider(),
        *it_di_overrides,
        units=it_units,
        app_settings=AppSettings(DEBUG_MODE=False),
        storage_settings=it_storage_settings,
        # Pinned rather than left to load_celery_settings()'s ambient .env
        # value -- _EagerCeleryProvider above already assumes the
        # Celery-enabled (staging-to-outbox) code path, so this suite's
        # assertions need that to hold regardless of a developer's own
        # CELERY_ENABLED override in .secrets (e.g. to manually test the
        # Celery-disabled inline-dispatch fallback).
        celery_settings=CelerySettings(ENABLED=True),
    )


@pytest.fixture(autouse=True)
def it_worker_runtime(it_fastapi_app: FastAPI) -> Iterator[None]:
    """
    A "background"-mode event handler runs via a Celery task that resolves
    its handler from get_worker_container() and blocks on
    loop_runtime.run_coroutine() -- in a real worker process, both are
    primed once at startup by the worker_process_init signal. This fixture
    does the same priming for one test, pointing get_worker_container() at
    THIS test's own app container (so DI overrides like a SpyEmailSender
    apply to handlers resolved during dispatch, exactly as they apply to
    everything else in the test).
    """
    loop_runtime.start_loop()
    worker_container.set_worker_container(it_fastapi_app.state.dishka_container)
    yield
    worker_container.clear_worker_container()
    loop_runtime.stop_loop()


@pytest.fixture
async def it_client(it_fastapi_app: FastAPI) -> AsyncIterator[httpx2.AsyncClient]:
    async with (
        asgi_lifespan.LifespanManager(
            it_fastapi_app,
            startup_timeout=LIFESPAN_MANAGER_STARTUP_TIMEOUT_S,
        ),
        httpx2.AsyncClient(
            transport=httpx2.ASGITransport(app=it_fastapi_app),
            base_url="http://test",
        ) as client,
    ):
        # Every write needs a CSRF token (docs/plans/17-security.md, Step 2c), so the client
        # follows the contract as a frontend does: one token up front, and the fresh one each
        # login or log-out hands out.
        await follow_csrf_contract(client)
        yield client


@pytest.fixture
async def it_sessionmaker(
    it_client: httpx2.AsyncClient,
    it_fastapi_app: FastAPI,
) -> async_sessionmaker[AsyncSession]:
    container = it_fastapi_app.state.dishka_container
    session_maker = await container.get(async_sessionmaker[AsyncSession])
    return cast(async_sessionmaker[AsyncSession], session_maker)


@pytest.fixture
async def it_db_clean(
    allow_destructive: None,
    it_sessionmaker: async_sessionmaker[AsyncSession],
) -> None:
    table_names = [table.name for table in mapper_registry.metadata.sorted_tables if table.name != "alembic_version"]
    if not table_names:
        return

    sql = "TRUNCATE " + ", ".join(f'"{name}"' for name in table_names) + " RESTART IDENTITY CASCADE;"

    async with it_sessionmaker() as session:
        await session.execute(text(sql))
        await session.commit()


@pytest.fixture
async def it_session(
    it_db_clean: None,
    it_sessionmaker: async_sessionmaker[AsyncSession],
) -> AsyncIterator[AsyncSession]:
    async with it_sessionmaker() as session:
        yield session


@pytest.fixture
async def it_rate_limit_redis(allow_destructive: None) -> AsyncIterator[Redis]:
    """
    A client on the test stack's Redis box for the abuse-limit counts (docs/plans/17-security.md,
    Step 1k; Decisions 46 and 49), emptied before the test, as it_db_clean empties the tables.

    FLUSHDB empties only this one box (REDIS_RATE_LIMIT_DB, 2 by default), never Celery's queue
    in box 0 or its results in box 1. It's still destructive, so it needs the same
    ALLOW_DESTRUCTIVE_TEST_CLEANUP guard as the table clean-up: only the test stack sets it.
    """
    settings = load_redis_settings()
    client = Redis(
        host=settings.HOST,
        port=settings.PORT,
        password=settings.PASSWORD or None,
        db=settings.RATE_LIMIT_DB,
    )
    try:
        await client.flushdb()
        yield client
    finally:
        await client.aclose()


@pytest.fixture
async def it_user_service(
    it_client: httpx2.AsyncClient,
    it_fastapi_app: FastAPI,
) -> UserService:
    container = it_fastapi_app.state.dishka_container
    user_service = await container.get(UserService)
    return cast(UserService, user_service)
