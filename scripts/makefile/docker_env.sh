#!/bin/bash
# The script is called from Makefile
set -eu -o pipefail

{
  echo "# This .env file is generated automatically for DOCKER environment by Makefile."
  echo "# Do not edit it directly; edit env.example / .secrets and Makefile instead."
  echo
  cat env.example
  if [ -f .secrets ]; then
    echo
    echo "# --- secrets from .secrets (not committed) ---"
    cat .secrets
    echo # guarantee a trailing newline even if .secrets' last line lacks one
  fi
} > .env

# COMPOSE_PROFILES is derived from CELERY_ENABLED and ENVIRONMENT, not set
# independently -- CELERY_ENABLED is the one setting that decides whether
# this deployment uses Celery at all. Appended last so it wins (.env parsing
# is last-value-wins) over anything set earlier in env.example/.secrets.
# "celery-development" additionally covers services that need both toggles at once
# (flower, redis-commander): a single service's profiles list is OR-matched
# against COMPOSE_PROFILES, so that AND has to be computed here instead.
#
# A profile names a reason to start services, never a container
# (docs/plans/17-security.md, Decision 45). Redis has one profile per user of
# it: "celery", and "rate-limit-redis" when RATE_LIMIT_STORE=redis keeps the
# abuse-limit counts there, so Redis starts even with CELERY_ENABLED=false.
# "rate-limit-redis-development" is its AND with development, for
# redis-commander (Decision 47), like "celery-development".
celery_enabled=$(grep -E '^CELERY_ENABLED=' .env | tail -1 | cut -d= -f2)
rate_limit_store=$(grep -E '^RATE_LIMIT_STORE=' .env | tail -1 | cut -d= -f2)
environment=$(grep -E '^ENVIRONMENT=' .env | tail -1 | cut -d= -f2)
if [ "$environment" != "development" ] && [ "$environment" != "production" ]; then
  echo "ERROR: ENVIRONMENT must be exactly 'development' or 'production' (got: '$environment')" >&2
  exit 1
fi
profiles=""
[ "$celery_enabled" != "false" ] && profiles="${profiles}celery,"
[ "$environment" = "development" ] && profiles="${profiles}development,"
if [ "$celery_enabled" != "false" ] && [ "$environment" = "development" ]; then
  profiles="${profiles}celery-development,"
fi
[ "$rate_limit_store" = "redis" ] && profiles="${profiles}rate-limit-redis,"
if [ "$rate_limit_store" = "redis" ] && [ "$environment" = "development" ]; then
  profiles="${profiles}rate-limit-redis-development,"
fi
# "search" starts the Elasticsearch container, only when search answers from it
# (docs/plans/11-search.md, Step 9).
search_backend=$(grep -E '^SEARCH_BACKEND=' .env | tail -1 | cut -d= -f2)
[ "$search_backend" = "elasticsearch" ] && profiles="${profiles}search,"
# "search-development" adds the Elasticvue dashboard, only in development (Step 15),
# like "celery-development" for Flower.
if [ "$search_backend" = "elasticsearch" ] && [ "$environment" = "development" ]; then
  profiles="${profiles}search-development,"
fi
# "localstack" starts the bundled LocalStack, a stand-in S3 for development only
# (docs/plans/12-file-storage.md, Decisions 39 and 40): anyone can read its
# buckets, so a production stack refuses it. `|| true`: an env.example without
# the switch means off, not a stopped script.
localstack_enabled=$(grep -E '^LOCALSTACK_ENABLED=' .env | tail -1 | cut -d= -f2 || true)
if [ "$localstack_enabled" = "true" ]; then
  if [ "$environment" != "development" ]; then
    echo "ERROR: LOCALSTACK_ENABLED=true is for development only (got ENVIRONMENT: '$environment')" >&2
    exit 1
  fi
  profiles="${profiles}localstack,"
fi
echo "COMPOSE_PROFILES=${profiles%,}" >> .env

# With LocalStack on, the app's S3 settings point at it, appended last so they
# win over env.example and .secrets (Decision 40). One address serves the app
# and the browser: inside Docker a network alias gives the name to the
# localstack container (docker-compose.yml), and on this machine LocalStack's
# public DNS points it at localhost. A presigned link is signed for its host,
# so both sides must use the same one. The keys are LocalStack's defaults,
# "test" and "test" (https://docs.localstack.cloud/aws/services/s3/), no secret.
if [ "$localstack_enabled" = "true" ]; then
  {
    echo
    echo "# --- the bundled LocalStack's S3 settings (LOCALSTACK_ENABLED=true) ---"
    echo "STORAGE_BACKEND=s3-compatible"
    echo "STORAGE_S3_ENDPOINT_URL=http://s3.localhost.localstack.cloud:4566"
    echo "STORAGE_S3_REGION=us-east-1"
    echo "STORAGE_S3_PUBLIC_BUCKET=public-files"
    echo "STORAGE_S3_PRIVATE_BUCKET=private-files"
    echo "STORAGE_S3_PUBLIC_BASE_URL=http://s3.localhost.localstack.cloud:4566/public-files"
    echo "STORAGE_S3_ACCESS_KEY_ID=test"
    echo "STORAGE_S3_SECRET_ACCESS_KEY=test"
  } >> .env
fi

# Prometheus/Grafana have no native way to read env vars into their own
# mounted config files (unlike Promtail's -config.expand-env) -- so their
# real config is generated from a .template here, the same way .env itself
# is generated above. See the .template files' own header comment.
app_service_name=$(grep -E '^APP_SERVICE_NAME=' .env | tail -1 | cut -d= -f2)
sed "s|\${APP_SERVICE_NAME}|${app_service_name}|g" \
  observability/prometheus/prometheus.yml.template > observability/prometheus/prometheus.yml
sed "s|\${APP_SERVICE_NAME}|${app_service_name}|g" \
  observability/grafana/provisioning/dashboards/dashboards.yml.template > observability/grafana/provisioning/dashboards/dashboards.yml

# app-overview.json's PromQL queries reference metric names prefixed by
# AppSettings.SERVICE_NAME with hyphens replaced by underscores (see
# main/setup.py's Instrumentator(metric_namespace=...)) -- Prometheus metric
# names can't contain hyphens, so this needs the normalized form, unlike the
# raw value used for the dashboard's own title/tags above.
app_service_name_metric="${app_service_name//-/_}"
sed -e "s|\${APP_SERVICE_NAME_METRIC}|${app_service_name_metric}|g" \
    -e "s|\${APP_SERVICE_NAME}|${app_service_name}|g" \
  observability/grafana/provisioning/dashboards/app-overview.json.template > observability/grafana/provisioning/dashboards/app-overview.json
