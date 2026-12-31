[![Mentioned in Awesome FastAPI](https://awesome.re/mentioned-badge.svg)](https://github.com/mjhea0/awesome-fastapi?tab=readme-ov-file#best-practices)

> **This README is just a quick-start summary, not the full guide.** For the complete walkthrough — the DDD/Clean Architecture explanation, every use case traced end-to-end with diagrams, configuration/deployment reference, and more — see the self-hosted documentation wiki under [`docs/wiki/`](docs/wiki/). Run `make wiki` (or `make upd`, which starts it alongside everything else) and open **http://localhost:8001** (`WIKI_PORT` in `env.example`).

> **AI agents: at the start of every session, and whenever the human asks to resume a conversation, read [`HUMANS.md`](HUMANS.md) first.** It is the human maintainer's own account of how they learn and think, and why their attention is the bottleneck this whole way of working is built around.

> **AI agents: read [`AGENTS.md`](AGENTS.md) before doing anything in this repository.** It is the single source of truth for how work is done here (TDD, permissions, verification commands, commits), and its rules override an agent's defaults.

Stay tuned. Refactor in progress, see [`legacy-2025`](https://github.com/ivan-borovets/fastapi-clean-example/tree/legacy-2025) branch for architecture docs

TODO:
- [x] Write tests
- [x] Add `email` and `phone_number` fields to `User` entity with value object validation
- [ ] Explain code and patterns in new README
- [ ] Make template project
- [x] Add domain events infrastructure (`DomainEvent` base class, `EventDispatcher` port, `UserRegisteredEvent`)
- [x] Add email sender port and adapter (`EmailSender` interface with SMTP/console implementations), with multi-recipient (to/cc/bcc) support
- [x] Add event dispatcher with per-handler sync/background dispatch (`EventHandler.DISPATCH_MODE`), background handlers delivered via Celery + Redis
- [x] Send welcome email on user registration as the first domain event use case
- [x] Add a transactional outbox for background event delivery, so a crash between commit and Celery publish can no longer silently drop an event (see `docs/plans/4-transactional-outbox.md`)
- [x] Add observability: structured logging, Prometheus metrics, Grafana dashboards, Loki/Promtail log aggregation, and email alerting on unhandled errors (see `docs/plans/2-observability.md`)
- [ ] Increase test coverage: several `core/commands`/`core/queries` files still have 0% unit coverage (exercised only at the integration level) — see `docs/plans/0-production-readiness-roadmap.md`
- [ ] Add automated coverage gating so a new, untested file/function in `core`/`inbound`/`outbound` fails CI instead of shipping unnoticed (`diff-cover`, or self-hosted SonarQube for an ongoing dashboard) — see `docs/plans/0-production-readiness-roadmap.md`
- [ ] Harden the CI workflow: pin each GitHub Action to its commit and declare `permissions: contents: read` — see `docs/plans/0-production-readiness-roadmap.md`
- [x] Move the remaining hardcoded container host ports (`prometheus`, `grafana`, `loki`, `adminer`) into `env.example`/`.secrets`, matching how the other five services already work
- [x] Make dev-only tooling (`grafana`, `prometheus`, `loki`, `promtail`, `adminer`, and — when Celery is enabled — `flower`, `redis-commander`) conditional on `ENVIRONMENT` (must be exactly `development` or `production`, validated), and stop hardcoding `ENVIRONMENT=development` as a Docker build arg
- [x] Gate Swagger UI (`/docs`, `/redoc`) behind `ENVIRONMENT=development`; `/openapi.json` stays reachable in both, e.g. for importing the schema into Postman/Insomnia
- [x] Centralize the app/service name behind `APP_SERVICE_NAME` for the Compose project/container names, Promtail's log filter, and Prometheus/Grafana's own config (`pyproject.toml`'s name is a documented manual exception — see `docs/plans/0-production-readiness-roadmap.md`)
- [x] Add a self-hosted documentation wiki (MkDocs + Material, ~50 hand-written content pages covering architecture/patterns/use cases) — see `docs/plans/5-self-hosted-docs-wiki.md`
- [x] Wiki: generate the dependency-graph and complexity diagrams from real code (`grimp`/`radon`) instead of hand-drawing them, so they can't drift stale — see `docs/plans/5-self-hosted-docs-wiki.md`'s Steps 2/3/5
- [x] Add an inbound CLI (`src/app/base/main/cli/`, `python -m app.base.main.cli` / `make cli args="..."`) so core commands/queries can be invoked directly from a terminal script for cron jobs, data seeding, and admin/ops actions, bypassing HTTP entirely — see `docs/plans/6-inbound-cli.md`
- [x] Add a public-facing API with API-key authentication (issue/list/revoke keys, usage stats, shared `GetOwnProfile`), mounted at `/public` alongside the private app — see `docs/plans/8-public-api-key-auth.md`
- [x] ~~Mount `GET /debug/test-error/` only in `development` (it's reachable in production today)~~ Deleted in plan 17; the development-only `/http_error/` tests alerting -- see `docs/plans/0-production-readiness-roadmap.md`
- [x] ~~Investigate a possible username-enumeration leak in the inbound CLI (a rule-breaking password for an existing username may get a different message than for an unknown one)~~ Confirmed and fixed in plan 17: the password rules come first, and an unknown username costs the same password work -- see `docs/plans/0-production-readiness-roadmap.md`
- [ ] Investigate why `docker compose down`/`stop` can fail to remove `worker`/`redis` at all (confirmed in `make test-docker`'s teardown, only `docker kill` recovers it) — see `docs/plans/0-production-readiness-roadmap.md`
- [ ] Find why `make upd` on a fresh database fails with `db_pg is unhealthy` until it's run a second time — see `docs/plans/0-production-readiness-roadmap.md`
- [x] Security plan (done in v0.21.0): rate limits, CSRF protection, security headers, password reset by email, account deletion and data export, and a check that refuses unsafe production settings — see `docs/plans/17-security.md`
- [ ] Harden for production use, what's left: secrets management, TLS, backups, a real deploy pipeline, email verification, and more — full prioritized backlog in `docs/plans/0-production-readiness-roadmap.md`
- [x] Add an organizations/multi-tenancy bounded context (`Organization`/`OrganizationMembership`, `OWNER`/`ADMIN`/`MEMBER` roles, expiring invitations with an invitation email, shared membership-based authorization) — see `docs/plans/9-organizations.md`
- [ ] Enforce Postgres Row-Level Security on organization-owned tables (needs the app to connect as a non-superuser database role first), parked on 2026-10-21, part-built on the branch `wip/row-level-security` -- see `docs/plans/0-production-readiness-roadmap.md`
- [ ] Add cross-organization staff access (read every organization, correct named fields, explicit staff grants), split out of the RLS plan to follow it -- see `docs/plans/0-production-readiness-roadmap.md`
- [ ] Add an append-only audit table for staff corrections across organizations (taken out of the RLS plan's scope; corrections are only logged there) -- see `docs/plans/0-production-readiness-roadmap.md`
- [x] Expose read-only organization queries (list my organizations, list members) on the public API with an API key; the invitation list and organization writes stay off the public API until API keys can be scoped -- see `docs/plans/0-production-readiness-roadmap.md`
- [ ] Add scoped API keys (organization-scoped, read vs. write) -- the prerequisite for any organization write over the public API -- see `docs/plans/0-production-readiness-roadmap.md`
- [x] Add paginated user and organization text search (prefix/search-as-you-type and keyword) -- Postgres built-in full-text search by default, Elasticsearch optional -- done in v0.22.0 — see `docs/plans/0-production-readiness-roadmap.md`
- [x] Add profile editing on the private API: a `description` on users, and self-service and admin user-profile editing (organization name/description editing shipped with Organizations) -- see `docs/plans/10-profile-editing.md`
- [x] Add file storage on the private API: an `images` field on users and organizations, and private documents (PDFs, images), local disk by default or any S3-compatible service (AWS S3, Cloudflare R2, MinIO) -- done in v0.23.0, with an optional LocalStack for trying S3 in development, full design in `docs/plans/12-file-storage.md`
- [x] Add opt-in public profiles for organizations and people, readable with no account, private by default -- done in v0.24.0 — see `docs/plans/0-production-readiness-roadmap.md`
- [x] Modular monolith restructuring — done in v0.20.0 (`docs/plans/16-modular-monolith.md`): the original app (Identity included) in `src/app/base/`, Organizations and Notifications as modules in `src/app/modules/`, domain-free building blocks (email) in `src/app/shared/`, kept apart by import contracts and a module registry. Identity as a module is a later, separate plan.
- [ ] Add Sentry error tracking (automatic error grouping/fingerprinting, release correlation) alongside the existing Prometheus/Loki/Grafana stack and email alerting — not yet started, full design in `docs/plans/13-sentry-error-tracking.md`
- [x] Selectively bring in the original author's "Autumn 2026 Updates & Fixes" (dependency upgrades closing every `pip-audit` finding, a partial-update sentinel, cause-chain logging, a configurable DB connect timeout, session/authorization/OpenAPI-example tests, a 75% CI coverage floor), one small test-first change at a time -- see `docs/plans/15-upstream-autumn-2026.md`
- [x] ~~Group `core/commands/` and `core/queries/` into folders by area (`users/`, `account/`, `organizations/`...), as `inbound/http/` already is -- pure relocation, no code rewritten~~ Superseded by the modular monolith (v0.20.0): Organizations' files left these folders; the rest are Identity's, and move when Identity becomes a module (item below) -- see `docs/plans/0-production-readiness-roadmap.md`
- [ ] Identity as a module (users, account, sessions, API keys, the CLI's user commands), in its own plan, once the modular monolith has proven itself (`docs/plans/16-modular-monolith.md`, "Follow-ups"), with its use cases in `account/` and `admin/` folders. Not yet planned — see `docs/plans/0-production-readiness-roadmap.md`
- [ ] Map every nullable value-object field with the original author's nullable-composite recipe (from profile editing) instead of an entity property and setter per field (`ApiKey`, `OrganizationMembership`) -- not yet started, see `docs/plans/0-production-readiness-roadmap.md`
- [ ] Build a frontend master template to match this backend -- most likely candidate: https://github.com/rmanguinho/clean-react -- not yet started, see `docs/plans/0-production-readiness-roadmap.md`
- [ ] Replace the dishka container with dependency injection written in plain Python and owned by the project, no DI framework, alongside or after the modular monolith -- not yet planned, see `docs/plans/0-production-readiness-roadmap.md`

Prerequisites
```shell
uv sync
source .venv/bin/activate
pre-commit install --hook-type pre-commit --hook-type pre-push
```

Generate `JWT_SECRET` and `PASSWORD_PEPPER` for `.secrets` (don't reuse the same value for both, and don't commit `env.example`'s `REPLACE_THIS_WITH_...` placeholders as real values):
```shell
python3 -c "import secrets; print(secrets.token_urlsafe(32))"
```
Run it twice, once per value. `secrets.token_urlsafe(32)` (stdlib, not the `random` module) generates a cryptographically secure, URL-safe string comfortably over both settings' `min_length=32` requirement.

Start in Docker
```shell
make upd
```

Start locally
```shell
make upd-local
alembic upgrade head
uvicorn app.base.main.run:make_app --host 0.0.0.0 --port 8000 --reload
# or `src/app/base/main/run.py` in IDE
```
Full API access:
- create user via sign up
- set its role to `super_admin` manually in DB
- log in as super admin

Stop
```shell
make down
```

Test (light paths)
```shell
make check
```
*Generates unit test coverage report. View in browser at `htmlcov/index.html`*

Test (all paths)
```shell
make test-docker
```
*Generates full integration test coverage report. View in browser at `htmlcov-docker/index.html`*

Test (one integration file)
```shell
make test-docker-file path=tests/modules/organizations/integration/with_infra/test_organization_lists.py
```
*Runs just that file (or directory) against the same throwaway Postgres/Redis stack as `make test-docker`, in about a minute instead of the full suite. For quick red/green cycles; no coverage report. Run the full `make test-docker` before committing.*

Full wiki pipeline (test, regenerate, build, serve)
```shell
make wiki-full
```
*Runs `make test-docker` (full integration suite against real Postgres/Redis), regenerates the dependency-graph/complexity pages from current code (`make wiki-generate`), builds the wiki to confirm it's clean (`mkdocs build`), then serves it live at* **http://localhost:8001** *(`WIKI_PORT` in `env.example`). One command instead of running those four separately.*

Generate a migration
```shell
make migration msg=<msg>
```
### Database Management (Adminer)

**Requires `ENVIRONMENT=development`** — Adminer doesn't start at all in `production`; it's dev-only tooling, not meant to be reachable on a real deployment.

Adminer is included in the docker-compose stack and starts automatically with `make upd`. Access it at **http://localhost:8080** with the following credentials:
- **System**: PostgreSQL
- **Server**: `db_pg` (or `fastapi-clean-example-db_pg-1`)
- **Username**: `postgres`
- **Password**: `password`
- **Database**: `clean-example`

### Observability (Prometheus, Grafana, Loki)

**Requires `ENVIRONMENT=development`** — none of Prometheus, Grafana, Loki, or Promtail start in `production`; neither Prometheus nor Loki has built-in authentication, so this stack isn't meant to run unattended on a real deployment. The app's own `/metrics` endpoint stays reachable regardless of `ENVIRONMENT` — it's just that nothing here is running to scrape/store/visualize it in `production`. With `METRICS_TOKEN` set (production refuses to start without one), `/metrics` answers only a request carrying `Authorization: Bearer <token>`, which Prometheus sends from its scrape config, and anyone else gets a 404; it's empty in development, so the local Prometheus reads it as before (`docs/plans/17-security.md`, Decision 65).

**What Each Tool Does:**
- **Prometheus**: Time-series database that scrapes and stores metrics from the `/metrics` endpoint every 15 seconds. Provides raw metric data, query language (PromQL), and alerting capabilities.
- **Grafana**: Visualization platform that queries Prometheus for metrics and Loki for logs, displaying them in customizable dashboards. Provides the "App Overview" dashboard with request rates, error rates, latency percentiles, and exception counts.
- **Loki**: Log aggregation system that stores and indexes structured logs from all application containers. Enables powerful log querying and filtering via Grafana.
- **Promtail**: Log agent that scrapes logs from Docker containers, parses them as JSON, and sends them to Loki for storage and indexing.

`make upd` starts a local observability stack alongside the app and automatically opens the key dashboards in your browser (`OPEN_DASHBOARDS` in `.secrets` picks which: a comma-separated list such as `docs,grafana,wiki`, or empty for none; `make open-dashboards` opens the same list on demand):

**Key URLs for Developers:**
- **Grafana Dashboards**: **http://localhost:3000** (login: `admin` / `admin`) - Main visualization interface with pre-configured dashboards for metrics and logs
- **Prometheus**: **http://localhost:9090** - Time-series database for raw metrics querying and alerting rules
- **App Metrics**: **http://localhost:8000/metrics** - Raw Prometheus metrics endpoint (what Prometheus scrapes)
- **Adminer**: **http://localhost:8080** - Database management interface (credentials below)
- **Flower**: **http://localhost:5555** - Celery task monitoring dashboard (see "Background Events" below)
- **Redis Commander**: **http://localhost:8081** - browse the actual Redis keys (see "Background Events" below)
- **Elasticvue**: **http://localhost:8082** - see what the search indexes hold, when `SEARCH_BACKEND=elasticsearch` (port `ELASTICVUE_PORT`; `docs/wiki/content/infrastructure-services/search.md`)

**What's Available:**
- **Metrics Dashboard**: Pre-configured "fastapi-clean-example: App Overview" dashboard with request rate, 5xx error rate, p50/p95/p99 latency, and unhandled exceptions by type
- **Log Aggregation**: Query logs via Grafana (Explore → Loki datasource) using structured queries like `{compose_service="app"} | json | exception_type="ValueError"`
- **Structured Logging**: Set `APP_LOG_FORMAT=json` (default in `env.example`) for filterable logs; `human` for readable terminal output
- **Critical Error Alerts**: Set `ALERT_ENABLED=true` and `ALERT_TO_EMAILS` (comma-separated; optionally `ALERT_CC_EMAILS`/`ALERT_BCC_EMAILS`) in `.env` to receive email alerts for unhandled 5xx errors (never 4xx validation errors). Rate-limited per exception type via `ALERT_COOLDOWN_S` to prevent inbox flooding during outages.

### Background Events (Celery, Redis)

Domain events are dispatched per-handler: each `EventHandler` declares its own `DISPATCH_MODE` (`"sync"` — awaited inline, blocking the response; or `"background"` — published to Celery, delivered by the `worker` service). See `docs/plans/3-celery-redis-events.md` for the full design.

**Flower/Redis Commander require `ENVIRONMENT=development`** (on top of `CELERY_ENABLED=true`) — they're monitoring dashboards, not infrastructure the app itself needs, so neither starts in `production`. `redis`/`worker` themselves are unaffected by `ENVIRONMENT` and run in both.

- **Flower**: **http://localhost:5555** - inspect task status, retries, and results
- **Redis Commander**: **http://localhost:8081** - browse the raw Redis contents directly: the broker queue (`REDIS_DB`, a Celery message per queued task, gone once consumed) and the result backend (`REDIS_RESULT_DB`, one key per finished task holding its state/return value until it expires)
- **Worker logs**: `docker compose logs -f worker` - see background handlers actually running
- Redis serves as both the Celery broker and result backend (two separate logical databases, `REDIS_DB`/`REDIS_RESULT_DB`)

**Deploying without Celery/Redis** (e.g. to save cost): set `CELERY_ENABLED=false` in `.secrets` (or your deployment's env config) and regenerate `.env` (`make docker-env`/`make local-env`). That's the only setting to change — `redis`/`worker`/`flower` are skipped automatically (`COMPOSE_PROFILES` is derived from `CELERY_ENABLED` and `ENVIRONMENT` together, not something you set directly), and every `"background"`-mode handler runs inline instead — slower (it blocks the response, same as a `"sync"` handler), but still reliably runs, rather than erroring or being dropped.

See [Makefile](Makefile) for more commands

## How to Commit

This project uses [pre-commit hooks](.pre-commit-config.yaml) that automatically run linting, type checking, vulnerability scanning, and formatting checks before every commit. Committing directly to `main` or `master` is blocked by the `no-commit-to-branch` hook.

### Commit Protocol

**1. Create a feature branch**
```shell
git checkout -b feature/<short-description>
```

**2. Stage and commit your changes using [Conventional Commits](https://www.conventionalcommits.org/)**
```shell
git add .
git commit -m "feat(scope): brief description (vX.Y.Z)"
```

Common prefixes: `feat`, `fix`, `chore`, `docs`, `refactor`, `test`

**3. Push the branch**
The pre-push hook runs the full integration suite (`make test-docker`, about 25 minutes) before anything is sent. `-u` links the local branch to its GitHub copy, so `gh pr create` finds it.
```shell
git push -u origin feature/<short-description>
```

**4. Create a Pull Request**
Use the GitHub CLI to open a PR for review.
```shell
gh pr create --title "feat(scope): brief description" --body "Detailed explanation of changes."
```

**5. Wait for the CI checks to pass**
Watch the PR's GitHub Actions checks until they finish; merge only once every check passes. The PR number is the number at the end of the URL `gh pr create` prints.
```shell
gh pr checks <PR number> --watch
```

**6. Merge and Delete Branch**
Once approved, squash and merge the PR, and automatically delete the feature branch.
```shell
gh pr merge --squash --delete-branch
```

### Pre-commit Hooks Summary

| Hook | Stage | What it does |
|------|-------|-------------|
| `code-check` | pre-commit | Runs linter, formatter, and type checker (`make check`) |
| `pip-audit` | pre-commit | Scans dependencies for known security vulnerabilities |
| `test-docker` | pre-push | Runs the full integration test suite before pushing |
| `no-commit-to-branch` | pre-commit | Blocks direct commits to `main` / `master` |
| `typos` | pre-commit | Catches common spelling mistakes in code and docs |

Thanks for your patience and support

[Acknowledgements](https://github.com/ivan-borovets/fastapi-clean-example/tree/legacy-2025?tab=readme-ov-file#acknowledgements)
