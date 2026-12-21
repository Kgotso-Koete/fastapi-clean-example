#!/bin/bash
set -e

PORT=${2:-8000}

case "$1" in
    start)
        alembic upgrade head
        if [ "${ENVIRONMENT:-development}" != "production" ] && [ "${SEED_DB_WITH_TEST_DATA:-false}" = "true" ]; then
            python scripts/seed_db.py
        fi
        # --no-proxy-headers: the app decides which proxies to believe (APP_TRUSTED_PROXIES), so uvicorn's own copy is off (docs/plans/17-security.md, Decision 19)
        exec uvicorn app.base.main.run_public_api:make_app_with_public_api --factory --host 0.0.0.0 --port "$PORT" --reload --no-proxy-headers
        ;;
    worker)
        # No separate `beat` command: the worker process starts its own
        # outbox-draining loop itself (see
        # src/app/base/main/worker/outbox_drain_loop.py, wired into
        # worker_process_init in celery_app.py) instead of a Celery Beat
        # schedule.
        exec celery -A app.base.main.worker.celery_app:celery_app worker \
            --loglevel=INFO \
            --queues="${CELERY_TASK_DEFAULT_QUEUE:-events}" \
            --concurrency="${CELERY_WORKER_CONCURRENCY:-2}"
        ;;
    pytest)
        alembic upgrade head
        shift
        exec pytest "$@"
        ;;
    *)
        exec "$@"
        ;;
esac
