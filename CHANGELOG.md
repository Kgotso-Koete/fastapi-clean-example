# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.24.0] - 2026-12-31: Public profiles, for organizations and people who choose them

Everything in the public profiles plan (`docs/plans/18-public-profiles.md`), built test-first on autopilot at the human maintainer's request, with every design decision the agent took listed in the plan for review ("Decisions taken on autopilot"). All 10 stories in `docs/plans/user-stories/18-public-profiles-user-stories.md` are built.

### Added
- **An organization's public profile,** `GET /api/v1/public-profiles/organizations/{id}/`, open to anyone with no account: its id, name, description and images, and nothing else. Its Owner or an Admin makes it public, or private again, with `PUT /api/v1/organizations/{id}/visibility/` (`{"visibility": "public"}` or `"private"`); a Member gets `403`, anyone else `404`.
- **A person's public profile,** `GET /api/v1/public-profiles/users/{username}/`, open to anyone: their username, description and picture, and nothing else. They make it public, or private again, with `PUT /api/v1/account/profile/visibility/`.
- **Everything starts private,** the organizations and accounts that existed before included, and a private, deactivated or missing profile answers the same `404`, `{"code": "HTTP_404_NOT_FOUND", "message": "Profile not found."}`, byte for byte, for organizations and people alike.
- **`Visibility`,** a two-value choice, `private` or `public`, in base's core, with room for a third.
- **Two migrations:** a `visibility` column on `organizations` (default `private`), and a `user_profile_visibilities` table beside `users`, so the original author's `User` doesn't change (`AGENTS.md` Clause 10.1); a deleted account's row goes with it.
- **Seed data:** the Avengers and tony-stark are public; every other organization and account stays private.
- The agent generated both migrations with `make migration` itself, an exception for plan 18 only that the human maintainer granted (the plan's Decision 16); `AGENTS.md`'s rule that only the human maintainer runs it is unchanged.

### Changed
- **`AGENTS.md` Clause 6.15, the ladder of Design: a hierarchy** (new): stories, then the plan, then the design commit, then build and test; what build and test teach sends the work back up to the story or the plan, changed there visibly before it climbs down again. Clause 8.6, the ladder of Verification, is now also called a hierarchy, and both point to the hierarchy of problems in `HUMANS.md` section 5.
- **Plan 12's human checks 2.3 and 7.5 show the uploaded picture's answer whole** (`| tee <file> | python3 -m json.tool`) instead of only saving it to a file, found while running plan 18's checks (`AGENTS.md` Clauses 6.14 and 9.9).

## [0.23.0] - 2026-12-30: File storage, on disk, AWS S3 or Cloudflare R2

Everything in the file storage plan (`docs/plans/12-file-storage.md`), built test-first: Steps 1 to 13, Decisions 28 to 42 added along the way. All 23 stories in `docs/plans/user-stories/12-file-storage-user-stories.md` are built.

### Added
- **A profile picture,** `POST` and `DELETE /api/v1/account/images/…`: at most one, in the user's own profile answer as `images` (on the cookie app and `/public`), on the original author's `User` by the human maintainer's exception (`AGENTS.md` Clause 10.2).
- **An organization's images,** `POST`, `PUT …/order/` and `DELETE /api/v1/organizations/{id}/images/…`: up to 10, the first being the logo, added, reordered and deleted by an Owner or Admin, and in every answer that returns the organization (its list, search, create and update, and `/public`).
- **Private documents,** for a user (`/api/v1/account/documents/…`) and for an organization (`/api/v1/organizations/{id}/documents/…`, an Owner or Admin uploads and deletes, every member lists and downloads): PDFs and pictures, at most 10 per owner, each download checked when it's asked for and sent as an attachment with `nosniff`. Another user's or organization's document is `404`.
- **Every file checked by its content and kept byte for byte:** JPEG, PNG and WebP pictures (and PDFs for documents), read by Pillow, an image over 33,177,600 pixels refused before it's decoded, and a random storage key, never the sent name. Size and count limits are settings (`STORAGE_*`): `413` over a size, `409` over a count.
- **One `FileStorage` port, one setting that names the provider** (`STORAGE_BACKEND=local`, `aws`, `r2` or `s3-compatible`, Decision 41): a folder on the server by default (public pictures served at `GET /files/…`), or AWS S3, Cloudflare R2 or another S3 service through one boto3 adapter, two buckets, and a `307` to a 60-second download link. A missing bucket, address, key or needed endpoint, or an endpoint given to `aws`, stops start-up, naming the setting and never its value.
- **Files on disk live on a named Docker volume,** `file_storage`, at `/srv/storage` in `app` and `worker` (Decision 42): the containers' user can't write the mounted project folder, so the default backend couldn't store a file in Docker. Found by simulating the human checks.
- **AWS download links name the bucket's region in their host** (cycle 12e), so buckets in regions launched after March 2019, such as Cape Town, work: boto3's default global address answered `400` there. Found on a real `af-south-1` bucket.
- **Files deleted with their owner,** through the outbox: deleting an account or an organization deletes its files in both places.
- **An optional LocalStack for trying S3 in development** (`LOCALSTACK_ENABLED=true` and a `LOCALSTACK_AUTH_TOKEN` in `.secrets`): `localstack/localstack:2026.12.2` in the `localstack` profile, its two buckets made at start-up, download links checked like AWS's, and the app's S3 settings pointed at it by `make upd`. Development only; LocalStack's free plan is non-commercial (Decisions 39 and 40).
- **Seed data:** tony-stark's picture, natasha-romanoff's private PDF, the Avengers' three images and their charter PDF.
- **Four tables, one migration each:** `user_documents`, `user_images`, `organization_images` and `organization_documents`, sharing one `StoredFile` mapping helper.
- **A wiki page on file storage,** `docs/wiki/content/infrastructure-services/file-storage.md`, with step-by-step set-up of AWS S3 and Cloudflare R2 buckets, a least-privilege AWS user and an R2 token, where each secret is shown only once, and how to choose a region or location.

### Changed
- **Dependencies:** FastAPI 0.142.2 to 0.168.4, for its per-route body limit (Decision 28); `pillow==13.0.0`, `python-multipart==0.0.37` and `boto3==1.45.8` added, and `moto[s3]==5.2.7` for development.
- **Only upload routes accept a body over 1 MiB** (Decisions 2 and 29): each upload route carries its own limit, and plan 17's front-door guard is raised to the largest. A write without its CSRF token is now refused (`403`) before any route reads its body (Decision 31).
- **A body refused by a route's limit no longer sends an alert email** (Decision 32): `GlobalExceptionMiddleware` passes Starlette's "413 already sent" signal on.
- **The worker's health check waits 30 seconds, not 15** (Decision 30): a healthy worker took about 16.
- **`env.example` lists every setting the app reads,** each with its default, names the options of each setting that takes only certain values, and opens with what goes in `.secrets`. 21 were missing: `SESSION_TTL_MIN`, `STORAGE_S3_ACCESS_KEY_ID`, `STORAGE_S3_SECRET_ACCESS_KEY` and `LOCALSTACK_AUTH_TOKEN` (named only in comments), and 17 code defaults, mostly the original author's (`APP_VERSION`, `APP_ROOT_PATH`, `APP_DEBUG_MODE`, `JWT_ALGORITHM`, `COOKIE_NAME`, `COOKIE_PATH`, `COOKIE_HTTPONLY`, `COOKIE_SAMESITE`, `SESSION_REFRESH_THRESHOLD_RATIO`, `PASSWORD_WORK_FACTOR`, `PASSWORD_MAX_THREADS`, `PASSWORD_SEMAPHORE_WAIT_TIMEOUT_S` and the five `SQLA_*`). Each value is the code's default, so nothing behaves differently.
- **The privacy wiki page** lists object storage as an outside service that receives personal information, with `STORAGE_BACKEND=aws`, `r2` or `s3-compatible`.
- **`AGENTS.md` Clause 8.6's note:** the full `make test-docker` runs only for core infrastructure or as the last run before a plan's human checks; each cycle runs its own integration files, and a module change its module's folder (2026-12-24, restated 2026-12-25).
- **`AGENTS.md` Clause 4.8's note:** on autopilot the agent may run `ls` and `find` itself, read-only.
- **`AGENTS.md` Clause 8.6 shows the whole ladder,** from the failing test to the human checks, with the agent's simulated human checks (correctness, cost and relevance) as the rung before them (2026-12-30).
- **`AGENTS.md` Clause 8.6(d): before the human checks, the agent also runs every check the commit's own hooks will run, spelling among them** (here the `typos` hook), so none is first met when the human commits; Clause 4.8's note lets it run `typos` on autopilot (2026-12-30).
- **`AGENTS.md` Clause 13.3(a) gives its reason:** the first commit, the stories and the plan, fixes the design goal every later build and test is measured against, and any change to it shows in the plan's diff (2026-12-30).
- **`AGENTS.md` Clause 6.10's note names use cases for whose thing they act on:** no possessive when only one kind exists (`log_in`), "my" when another owner exists (`upload_my_document`), not "own" in new code; the two existing "own" use cases keep their names. The Identity module's roadmap item (and the README's checklist) now says its use cases go in `account/` and `admin/` folders (2026-12-30).
- **`AGENTS.md` Clause 9.10, new:** the agent carries out every human check itself, exactly as written, before handing them over; fixes what differs; checks that each one proves a story and shows what tests can't, removing checks and steps that show nothing new; and records the runs in the plan (2026-12-29, relevance added 2026-12-30).
- Before v1.0.0 no file is kept across an upgrade (`AGENTS.md` Clause 6.12): `make down` empties the database but leaves the `file_storage` volume, so earlier files stay there with no row.

## [0.22.1] - 2026-12-23: File storage plan 12 and its user stories

Documentation only: the plan and stories for file storage, committed before any of it is built (`AGENTS.md` Clause 13.3).

### Added
- **The file storage user stories,** `docs/plans/user-stories/12-file-storage-user-stories.md` (feature code `FIL`): 23 stories in 7 domains. A profile picture and an organization's images (the logo first), each an `images` field returned inside its owner's answer, private documents for users and organizations, a threat model with its abuse cases, files deleted with their owner, and one setting to choose the server's disk, AWS S3 or Cloudflare R2.

### Changed
- **`docs/plans/12-file-storage.md` is researched and rewritten** for the modular monolith and today's rules: a skateboard first (a user's own documents on disk, end to end), then the `images` field of users and organizations, organization documents, deletion with the owner, and S3 or R2. 26 decisions, each beside its source (the OWASP File Upload Cheat Sheet, the AWS S3, Cloudflare R2, Pillow and boto3 documentation, and the storage code of apptension/saas-boilerplate, Zulip and Mastodon). Six were the human maintainer's, including an `images` field on `User` and `Organization`, returned inside their own answers (Decision 26). The other five: build it now without Row-Level Security, a larger body limit for upload routes only, the storage adapters in `shared` with each owner's records beside the owner, every file kept byte for byte (no thumbnails, no re-saving) so nothing an uploader sent is lost, and one reusable `StoredFile` value object with one table per owner, so a later module (billing, say) attaches files the same way. The plan lists every stored and returned field of images and documents, including a `sha256` of the stored bytes.
- **`AGENTS.md` Clause 10.2's note** names a second exception to Clause 10.1: the original author's `User` gains an `images` field, with its mapping, its loading and the own-profile answer, and nothing else.
- **The roadmap's Row-Level Security item** says file storage is built before it too, by the human maintainer's decision; it is revisited in a few months.

## [0.22.0] - 2026-12-23: Search, on Postgres or Elasticsearch

Everything in the search plan (`docs/plans/11-search.md`), built test-first: Steps 1 to 15, Decisions 16 to 25 added along the way. All 8 stories in `docs/plans/user-stories/11-search-user-stories.md` are built.

### Added
- **Account search for admins,** `GET /api/v1/users/search/?q=…`: by the first letters of words in a username or an email address, in any order, with the users list's fields and paging. A USER gets `403`.
- **A member's search of their own organizations,** `GET /api/v1/organizations/search/?q=…`: by name or description, a name match first, over accepted memberships only; nobody else ever finds an organization.
- **The search box's shared rules** (`SearchQuery`): letters and digits only, 2 to 100 characters, at most 5 words; paging capped at 100 a page and 10,000 deep (`422` beyond).
- **Postgres full-text search by default,** with GIN indexes on accounts and organizations (two migrations).
- **Elasticsearch, optional** (`SEARCH_BACKEND=elasticsearch`, `ELASTICSEARCH_*`): an `elasticsearch` 9.6.0 container in the `search` profile, password on, capped at 1 GB, its data in the named volume `elasticsearch_data`, so the index survives a recreate (Decision 24). The same search tests pass on both backends (`make test-docker search=elasticsearch`).
- **The Elasticsearch indexes kept in step through the outbox:** new events for profile edits and for creating, updating and deleting organizations (deleted with their last owner's account too), and one index handler per unit. Base subscribes its own handler in `BASE_WEB_SUBSCRIPTIONS` and `BASE_CLI_SUBSCRIPTIONS` (Decision 19).
- **`make cli args="search reindex"`:** rebuilds every index from Postgres after an admin login, while searches keep answering. Each unit lists its rebuilder in `SEARCH_INDEX_REBUILDERS` (Decision 20).
- **A wiki page on search,** `docs/wiki/content/infrastructure-services/search.md`.
- **An Elasticsearch dashboard, Elasticvue** (`cars10/elasticvue:2.0.2`), in development with `SEARCH_BACKEND=elasticsearch`: already connected to the bundled container, on `ELASTICVUE_PORT` (8082), and opened by `make upd` when `OPEN_DASHBOARDS` lists `elasticvue`. The Elasticsearch container allows that one origin (CORS).

### Changed
- **Dependencies:** `alembic` 1.20.0 to 1.20.1, which stops a false change being detected in the search indexes (Decision 16); `elasticsearch[async]==9.6.2` added.
- **`AccountDeletionParticipant.delete_sole_owned_items` returns the events for what it deleted,** which account deletion dispatches with its own.
- **With Celery off, a failed `"background"` handler is logged, not raised** (Decision 21): the change it follows is already saved, so the request no longer answers 500 when, say, the email server or Elasticsearch is down. With Celery on, the worker still retries it. `"sync"` handlers still fail the request.
- **Postgres's health check tries 30 times, not 5** (`docker-compose.yml`): a fresh database had sometimes not finished setting up within 10 seconds, so the first `make upd` after `make down` stopped with `db_pg … is unhealthy`.
- **`AGENTS.md` Clause 13.1's note:** `gh pr checks` is handed over with the real PR number.
- **`AGENTS.md` Clause 9.6(d):** every human-check command opens with a `# CHECK N.M: …` label, so pasted terminal output can be matched to its step, repeats included.
- **`AGENTS.md` Clause 8.6's note:** `search=elasticsearch`, a second narrower form of the Docker test commands like `unit=`, which runs the search tests against Elasticsearch (Decision 13).
- **`AGENTS.md` Clause 6.14, new:** make the invisible visible. What can't be seen gives no feedback, so the few out-of-sight parts that drive most of the complexity, design consequences or activity (the 80/20 Rule, now a defined term in Clause 1.1) come with a way for a person to look inside them, the lightest that works first.

## [0.21.2] - 2026-12-21: Search plan 11 and its user stories

Documentation only: the plan and stories for search, committed before any of it is built (`AGENTS.md` Clause 13.3).

### Added
- **The search user stories,** `docs/plans/user-stories/11-search-user-stories.md` (feature code `SCH`): 7 stories in 4 domains. The rules for the search box, account search for admins, a member's search of their own organizations (by name or description, and never shown to a non-member), and the optional Elasticsearch backend.

### Changed
- **`docs/plans/11-search.md` is researched and rewritten** for the modular monolith: Postgres search first, then Elasticsearch behind the same ports, in one plan. 15 decisions, each beside its source (PostgreSQL 18 and Elasticsearch documentation, OWASP cheat sheets, and the search code of Mastodon, Zulip and Saleor). Its human checks log in with a CSRF token.
- **The stories files' test counts cite the latest full run** (2026-12-21, 1611 passed), and the security stories' Committed column shows v0.21.0.

## [0.21.1] - 2026-12-21: A shared header for HUMANS.md and AGENTS.md

### Changed
- **`HUMANS.md` and `AGENTS.md` open with the same header:** the date each was last updated, the Human Designer's name, and the master-copy line. In `HUMANS.md` the master-copy line moves to the top from under the first heading, and the date leaves the sign-off at the bottom, so it is kept in one place.

## [0.21.0] - 2026-12-20: Security: abuse limits, CSRF, password reset, privacy and safe operation

Everything kept in the security plan (`docs/plans/17-security.md`), built test-first and then checked by hand with 34 human checks. 38 of the 52 stories in `docs/plans/user-stories/17-security-user-stories.md` are built or partly built; 14 are deferred, each with its reason. The abuse limits, the CSRF check, the security headers and the absolute session lifetime are on by default, each with its own switch in `env.example`.

### Added
- **Abuse limits** (`RATE_LIMIT_*`): failed logins per username and per IP address, sign-ups per IP address, requests per IP address and per API key (`429` with `Retry-After`), request bodies over 1 MiB (`413`), and too many requests at once (`503`). The counts live in Postgres by default, or in Redis with `RATE_LIMIT_STORE=redis`, and hold only hashes, never a username or an address. The CLI login shares the per-username count.
- **CSRF protection** (`CSRF_ENABLED`): `GET /api/v1/account/csrf-token/`, and an `X-CSRF-Token` header on every write outside `/public`.
- **Security headers** on every response (`SECURITY_HEADERS_ENABLED`), and an absolute session lifetime of 8 hours (`SESSION_ABSOLUTE_TTL_MIN`) on top of the idle limit.
- **Password reset by email:** `POST /api/v1/account/password-reset/` and `.../password-reset/confirm/`. A link works once, for 30 minutes, and using it ends every session. Every password change emails the account's owner.
- **Privacy (POPIA):** a user can download or be emailed their organization memberships as CSV, and delete their account (`POST /api/v1/account/delete/`), with an email confirming it. `retention purge` on the CLI deletes ended sessions and finished rate-limit counts.
- **A production safety check:** with `ENVIRONMENT=production`, the web app, the worker and the CLI refuse to start on unsafe settings, such as `COOKIE_SECURE=false` or a placeholder secret, and name each one.
- **`METRICS_TOKEN`:** `/metrics` answers 404 without it once it's set; production requires it. **`APP_TRUSTED_PROXIES`:** which reverse proxies' `X-Forwarded-For` to believe; none by default.
- **Four migrations:** the rate-limit counts, `auth_sessions.created_at`, the password-reset tokens, and keeping an organization when the user who created it is deleted.
- **Documentation:** the wiki page `docs/wiki/content/security/privacy-operator-duties.md` (outside services, retention, and a breach runbook), what an HTTPS proxy must do in `production-deployment.md`, and stories files for accounts and admins (`account-user-stories.md`, `admin-user-stories.md`).

### Changed
- **Breaking, for cookie clients:** every POST, PUT, PATCH and DELETE on the private API needs a CSRF token, logging in and signing up included. API-key clients are unaffected.
- **Breaking, for production:** the cookies are named `__Host-auth_token` and `__Host-csrf_token`, and a deployment with unsafe settings no longer starts.
- **An admin setting a user's password** now ends all of that user's sessions.
- **The `app` and `worker` containers' logs rotate** at 50 MB, keeping 10 files.
- **`agents.md` and `humans.md` are now `AGENTS.md` and `HUMANS.md`.**
- **`AGENTS.md` is rewritten in the form of a contract** (not legally binding) between the Human Designer and the Agentic AI, with `HUMANS.md` as its governing principles. General Clauses fit any project; the software details sit under each one as Implementation Notes, replaced when the agreement moves to another project (Schedule 1). Older citations such as "`AGENTS.md` 1.3" are looked up in Schedule 2. New rules since 0.20.4: foundations before fast results (Clause 2.7), research sources weighed by what they stand to lose (6.11), starting small and growing in working versions (6.13), automated verification first and human judgement last (8.8), a kept history (13.7), a master copy that other projects check before each commit (15.3), no secrets in logs (11.2), long commands split over several lines (5.4), and re-reading both documents before every RED and GREEN (7.1).

### Fixed
- **Usernames could be told apart by how long a login took,** over HTTP, on the API-key route and in the CLI. An unknown username now costs the same password work.
- **A settings error printed the values next to it,** a real password included, into the log. It now names the setting only.
- **`make test-docker` could send real emails** when `.secrets` named a real mail server: the test stack's worker delivered what the tests left in the outbox. `docker-compose.test.yml` now always writes emails to the log.
- **`make check` failed on a fresh clone and in CI,** with no `.env`: the production safety check loaded every setting, `JWT_SECRET` included, before looking at `ENVIRONMENT`, and the worker runs it as its file is imported. Outside production it now stops after reading `ENVIRONMENT`.

### Removed
- **`GET /debug/test-error/`,** which let anyone cause a 500 in production. `/http_error/` (with `APP_DEBUG_MODE=true`) tests alerting in development.

## [0.20.4] - 2026-11-18: Security plan 17 and its user stories

### Added
- **`docs/plans/17-security.md`:** the security plan, researched OWASP first (cheat sheets, ASVS 5.0, the Top 10 2025) with reference code read and linked at pinned commits. Seven domains, built in this order: abuse limits, browser-facing, errors and inputs, account recovery and trust, privacy and South Africa's POPIA, who may do what, and running it safely (always last). 18 decisions, all taken, one commit per domain. Nothing is built yet.
- **`docs/plans/user-stories/17-security-user-stories.md`:** 52 security stories (feature code `SEC`), each domain opening with a four-question OWASP threat model, abuse cases for the attacker, and a Threat column. 14 stories are protections that existed before the plan; 6 are deferred and greyed out (the second factor, scoped API keys, a secret store, a production compose file).
- **The plan's ground rule:** tried and tested industry conventions over newer methods, so anything that goes wrong can be researched and troubleshot by a web developer.
- **`AGENTS.md` 1.4:** a feature's stories and plan are committed before the first RED, and later commits update the plan with what the code teaches. **`AGENTS.md` 6.1:** the threat-model rows, the Threat column and deferred rows in stories files.
- **`docs/plans/user-stories/README.md`:** the `SEC` feature code.

## [0.20.3] - 2026-11-18: Revoke-invitation integration test, and red 0/0 for missing tests

### Added
- **An integration test for revoking an invitation** (`ORG.D2.OM.J2.A2`): `test_remove_returns_204_and_an_admin_revokes_a_pending_invitation` in `tests/modules/organizations/integration/with_infra/test_membership_management.py`. Through the real HTTP stack and Postgres, an Admin's `DELETE .../members/{membership_id}/` on a pending invitation answers 204, the row is gone, and the invitee's invitation list goes from 1 to 0.
- **`AGENTS.md`:** a request to write RED or GREEN code goes at the bottom of the message, under its own heading (1.5); every session and every resume reads `HUMANS.md`, then `AGENTS.md` and `README.md`, in full (top); a story with no tests of a kind shows `0/0` for that kind in red, and red is used for nothing else (6.1).
- **`docs/plans/user-stories/README.md`:** a "Missing tests show in red" section, so the rule stays even when every story has its tests.

### Changed
- **`docs/plans/user-stories/9-organizations-user-stories.md`:** `ORG.D2.OM.J2.A2` is now `1/1 (BU), 1/1 (BI)`, so every Organizations story has unit and integration tests; snapshot and counts dated 2026-11-18.
- **`docs/plans/9-organizations.md`:** the known test gap is closed.

### Fixed
- **`README.md`'s commit protocol:** an explicit push step (`git push -u origin feature/<short-description>`) before the pull request; the protocol went from committing straight to `gh pr create`.

## [0.20.2] - 2026-11-17: HUMANS.md, AGENTS.md at the root, and user stories with counted tests

### Added
- **`HUMANS.md`** (with `humans.svg`) at the repo root: the human maintainer's account of how they learn. `AGENTS.md` and the README tell every AI agent to read it at the start of each session and whenever a conversation is resumed.
- **User stories as the north star of feature design** (`docs/plans/user-stories/`): every plan links to its feature's stories file, and human checks follow the stories' journeys. `9-organizations-user-stories.md` (feature code `ORG`, 17 stories in 4 domains) was written after the feature was built, and is the template for future stories files.
- **Tests counted per story:** a `story` marker (registered in `pyproject.toml`) on each Organizations unit and integration test names the stories it proves, and `tests/conftest.py` prints each story's passed/run counts by kind (BU unit, BI integration, BS sanity, BSm smoke) at the end of every pytest run. The stories file's Tests passing column is copied from a full `make test-docker` run.
- **`AGENTS.md`:** copy markers, command blocks and readable over short (1.1); journey-based human checks, written once a domain is built, with a clear start and end (1.3); what autopilot covers (1.5); use cases drive every design, and decisions come one at a time, scored (4.10); user stories, their IDs and status columns, and tests that mirror the code while stories cut across it (6.1); external behaviour cited from its own docs (6.2); explain simply (7).

### Changed
- **`AGENTS.md` moved from `docs/plans/` to the repo root.** Every link and mention outside this changelog points to the new place; earlier entries below keep the old path, as it was then.
- **`docs/plans/9-organizations.md`:** links to its stories file, and records a known test gap: revoking an invitation (`ORG.D2.OM.J2.A2`) has a unit test but no integration test.

## [0.20.1] - 2026-11-14: Import-boundary human checks

### Added
- **Plan 16's human checks, check 8:** five checks that each add a throwaway file with one forbidden import, run `lint-imports` on the real code, see the matching contract broken, and delete the file (`base` importing a module, Organizations importing Notifications, another module reaching Organizations' internals, a module importing `shared`, `core` importing `outbound`), then a final check that all 13 contracts are kept and nothing was left behind.

## [0.20.0] - 2026-11-14: Modular monolith: base, Organizations and Notifications modules, shared

The app is split into units (`docs/plans/16-modular-monolith.md`): the original app in `src/app/base/`, unchanged below the prefix; two modules, Organizations and Notifications, in `src/app/modules/`; and domain-free building blocks in `src/app/shared/`. Routes, responses, the database and the CLI's commands are unchanged; characterisation tests written before the first move prove it.

### Added
- **The module registry** (`src/app/base/main/modules.py`): each unit describes itself in its own `main/module.py` (needs, event subscriptions, providers per entrypoint, routers, table mappings, seeds), and every entrypoint builds itself from `UNITS`. Every entrypoint refuses to start, naming both, when a registered unit needs one that isn't registered.
- **Seven import contracts for the units** (13 in all): `unit-order`, `unit-layers`, `module-order`, `module-core-uses-base-core-only`, `outbound-not-base-inbound`, `organizations-internals` and `shared-internals`; the four CQRS contracts now cover every module. Each is tested against a fake violation and the real graph (`tests/base/unit/architecture/`).
- **Characterisation tests** (`tests/base/characterisation/`): both OpenAPI documents against committed snapshots, every container's bindings, the mapped tables and the CLI's command tree.
- **Feature-delete tests:** the web app and the CLI built without Notifications start, sign up, and send no email.
- **`unit=<name>`** for `make check` and `make test-docker`: one unit's tests, for quick feedback; an unknown name, or a unit with no tests for that run, stops make before pytest runs.
- **Wiki:** a "Units: base, Modules and shared" page, a "Characterisation Tests" page, and a unit graph generated from the code by `scripts/wiki/dependency_graph.py`.

### Changed
- **Every import path:** `app.core…` → `app.base.core…` (and the same for `inbound`, `outbound`, `main`); Organizations under `app.modules.organizations…`, Notifications' handlers under `app.modules.notifications…`, the email adapters and `EmailSettings` under `app.shared…`. Tests mirror the code: `tests/base/`, `tests/modules/<name>/`, `tests/shared/`.
- **Entrypoints:** `uvicorn app.base.main.run_public_api:make_app_with_public_api`, `python -m app.base.main.cli`, `celery -A app.base.main.worker.celery_app:celery_app`; the `make` targets are unchanged.
- **Logger names:** every moved module's logger is named after its new path, which shows in the JSON logs' `logger` field; a log filter or dashboard that matches on the old names needs updating.
- **Outbox rows and queued Celery messages written before this version** name event and handler classes by their old import paths and are not delivered after it.
- **Email** is bound once, by `shared`'s `SharedEmailProvider`, for the web app, the CLI and the worker, replacing the two identical `provide_email_sender()` methods.
- **Documentation:** every wiki page's paths; the sentences the restructuring made untrue; the README and roadmap; `docs/plans/AGENTS.md` 1.1 (every value to copy in its own code block), 1.3 (`unit=`; human checks cover what the tests can't show, reuse the running stack, and explain every command and flag), 2.3 and 3.1.

### Removed
- `tests/integration/with_infra/organizations/test_rls_spike.py`: plan 9's Step 9 experiment, which tested no app code; the parked `wip/row-level-security` branch keeps its copy.

## [0.19.1] - 2026-10-21: Row-Level Security parked, modular monolith plan, one-file Docker test runs

### Added
- **`make test-docker-file path=...`:** runs one integration test file (or directory) in the same throwaway Docker test stack as `make test-docker`, migrations first and without coverage, in a minute or two instead of the full suite. For quick RED/GREEN cycles; the full `make test-docker` still runs before every commit. Documented in the README and `docs/plans/AGENTS.md` 1.3.
- **`docs/plans/16-modular-monolith.md`:** the researched plan to restructure into one registrable module per bounded context (Identity, Organizations, Notifications, plus a shared kernel and a platform module), not yet started.
- **Roadmap items:** cross-organization staff access and an audit table for staff corrections (both split out of plan 14), a frontend template (candidate: https://github.com/rmanguinho/clean-react), and replacing the dishka container with dependency injection written in plain Python.
- **`docs/plans/AGENTS.md`:** commands come as one ordered checklist, each in its own block with a purpose and a breakdown, nothing new is proposed while outputs are outstanding, and an edit's approval and its commands never share a message (1.1); a commit closes a whole plan (1.4); never break application code to prove a test can fail (2.1); no application or security logic in generated files such as migrations (4.7, new).
- `ai_research/` is git-ignored, so local research copies stay on the machine that downloaded them.

### Changed
- **Postgres Row-Level Security (`docs/plans/14-row-level-security.md`) is parked.** The work so far is on the branch `wip/row-level-security`, not merged; none of its code is on `master`. The plan now covers customer isolation only (staff access and the audit table moved to the roadmap), records the research since 2026-10-02 and a new order of work, and its status says how to resume.
- **Sequencing** (roadmap, README and plan 16): RLS no longer comes before the modular monolith; the modular monolith comes before search and file storage, and file storage follows search.
- **`docs/plans/AGENTS.md` 3.1:** the modular monolith restructuring is the one exception to the original-author rule, widened on 2026-10-17 to allow rebuilding the composition from a module registry (also recorded in `docs/plans/9-organizations.md`).
- **README:** a callout telling AI agents to read `docs/plans/AGENTS.md` first.

## [0.19.0] - 2026-10-12: Profile editing: user descriptions, self-service and admin profile edits

### Added
- **A description on users:** `User.description`, optional (`Description | None`), using the `Description` value object organizations use (1 to 1000 characters, line breaks allowed). Stored in a new nullable `users.description` column (migration `0014ed692f74`, `add description to users`, no backfill). It's mapped with the original author's nullable-composite recipe (`outbound/persistence_sqla/mappings/composite/`: a factory that returns `None` for `NULL`, and a `__composite_values__` patch run by `patch_composite()` in `map_tables()`), so the entity keeps a plain attribute. The description shows wherever the profile does: `GET /api/v1/account/profile/`, `GET /public/v1/account/profile/`, the users list, and the login and sign-up responses.
- **Editing your own profile:** `UpdateOwnProfile` (`outbound/auth_ctx/handlers/`, beside `ChangePassword`) at `PATCH /api/v1/account/profile/`, a partial update of `username`, `email`, `phone_number` and `description`.
  - A field left out stays unchanged, `null` clears the description, and every value is validated before anything changes.
  - Changing the email needs the right `current_password`: missing or wrong is `403 Invalid password.`, the original author's `ReAuthenticationError`.
  - Answers `200` with the updated profile.
- **An admin editing another user's profile:** `UpdateUserProfile` (`core/commands/`) at `PATCH /api/v1/users/{user_id}/profile/`, authorized like `SetUserPassword` (`CanManageRole`, then `CanManageSubordinate`): an ADMIN edits a USER, a SUPER_ADMIN edits an ADMIN, and no target password is needed. An unknown user is `404`.
- Both routes answer `409` for a username, email or phone number another account has, declare Swagger request examples, and are on the private API only: an API key can't change the account's login identifiers.
- **Dev-only DB seeding:** seeded users have fixed ids (`e0000000-0000-4000-8000-0000000000NN`, `NN` being the last two digits of their seeded phone number), and `tony-stark` and `natasha-romanoff` have descriptions.
- **Tests:** unit tests for `User.description`, the composite recipe and both use cases; integration tests for the description's persistence, both routes (including the state after every refusal), and the description in the profile, the users list and the login response.
- **Documentation:**
  - `docs/plans/10-profile-editing.md`: the design, its decisions, the step-by-step record and the human checks.
  - Wiki: new `Account: Update Own Profile` and `Users: Update User Profile` pages; the nullable-composite recipe in `database-models.md`; `User.description` and `UserQm.description` in the other Data Models pages and `database.md`; the new routes and command in `inbound-layer.md`, `core-layer.md`, `authorization-rbac.md`, `users-grant-admin.md` and the Overview; the fixed seed ids in `quick-start-docker.md`; the new commit step in `version-control.md`.
  - `docs/plans/AGENTS.md` 1.3: human-check commands show whole objects, never a few picked fields.

### Changed
- **`omit_if_missing()`** (`inbound/missing.py`, the original author's) takes `value: T | MISSING` instead of `value: T`, so mypy accepts a real call (a `str | MISSING` field becoming `str | Omitted`). The body and behaviour are unchanged; profile editing is its first caller.
- **`UserQm.description` has no default,** so mypy rejects any `UserQm(...)` that leaves it out. `LogIn` passes the stored description and `SignUp` passes `None`; a default had let the login answer `"description": null` for a user who had one, which the human checks caught before release (pinned by a test in `test_log_in.py`).
- **README Commit Protocol:** a new step 4 watches the PR's CI checks (`gh pr checks <PR number> --watch`) before merging.
- **Documentation:** `README.md` and the roadmap mark profile editing done, and add an open item for `make upd` failing on a fresh database until it's run twice.

## [0.18.0] - 2026-10-09: Upstream autumn 2026 updates: dependency upgrades, safer error logs, connect timeout, request examples

Selected pieces of the original author's "Autumn 2026 Updates & Fixes" commit (https://github.com/ivan-borovets/fastapi-clean-example/commit/5d68d52c9635c7da74d4d45ffb58493f267531aa), brought in by hand, one test-first step at a time; the full record of what was taken, adapted and left out is `docs/plans/15-upstream-autumn-2026.md`.

### Added
- **Configurable database connect timeout:** `SQLA_CONNECT_TIMEOUT_S` (`SqlaSettings.CONNECT_TIMEOUT_S`, whole seconds, default 5, minimum 1, since Postgres reads 0 as "wait forever") replaces the 5 hard-coded in `main/ioc/outbound.py`. Tests: `test_loader.py`, and `tests/unit/main/ioc/test_outbound.py`, which proves the value reaches the driver.
- **The "omitted" sentinel for partial updates:** `OMITTED` and `apply_when_present()` (`src/app/core/common/sentinels.py`) and `omit_if_missing()` (`src/app/inbound/missing.py`), so a `PATCH` can tell "field left out" from "field sent as `null`". Not used by a route yet; `docs/plans/10-profile-editing.md` is the first consumer.
- **Request-body examples in Swagger:** every route with a JSON body (9 on the cookie app, `POST /public/v1/api-keys/` on the public API) declares a sample request with `Body(openapi_examples=...)`, in `inbound`, using values that pass `core`'s rules and seeded accounts where the request acts on existing data.
- **OpenAPI sanity tests** (`tests/sanity/inbound/http/`, run by `make check`): the original author's checks that every example is valid against its schema, uses only its fields and fills every field at least once, plus guard tests for the checker; a check added here that every JSON body declares an example; and a test that every route path ends in `/`. New dev pin `jsonschema==4.26.0`.
- **Tests for existing behaviour** (`tests/integration/with_infra/`), none of which found a bug:
  - Login sessions in the database: logout deletes the session row; a session deleted on the server or past its expiry gets `401`; a user deactivated mid-session gets `403` and loses every session; deactivating a user deletes their sessions; a session near expiry is renewed; login creates exactly one session, and a refused login none.
  - A refused (`403`) request changes nothing: the target's password, activation and role, and no user is created.
  - Super admins over HTTP: one can't act on another super admin, and can manage admins.
  - Password changes are proven by the new password verifying; the users list returns an empty page past its total with the real total.
- **A 75% coverage floor in CI:** a "Check coverage" step after `make test-docker` (`.github/workflows/ci.yaml`) fails the run when the combined unit and integration coverage drops below 75% (94% today).

### Changed
- **Dependency upgrades**, each changelog read first and every pin exact: `alembic` 1.20.0, `fastapi` 0.142.2, `psycopg[binary]` 3.3.6, `pydantic-settings` 2.15.0, `pyjwt[crypto]` 2.15.1, `sqlalchemy` 2.0.54, `uuid-utils` 1.0.0, `uvicorn` 0.54.0, and new direct pins `pydantic==2.13.5` and `starlette==1.7.0`; dev tools `httpx2` 2.13.1, `import-linter` 2.15, `mypy` 2.4.0, `pip-audit` 2.10.1, `pytest` 9.1.1, `pytest-asyncio` 1.4.0, `ruff` 0.16.10, `slotscheck` 0.21.0, `tombi` 1.7.3. Vulnerable transitive packages are pinned exactly in `[tool.uv] constraint-dependencies` (`anyio` 4.14.2, `cryptography` 50.0.0, `msgpack` 1.2.1, `pip` 26.2, `urllib3` 2.8.0, `virtualenv` 21.7.13).
- **SQLAlchemy's deprecated mypy plugin removed,** with the `sqlalchemy[mypy]` extra, which also put `mypy` into the production image.
- **Handled-error logs name the cause:** `log_info` (`inbound/http/errors/callbacks.py`) adds `; caused by: <type>` when the error was raised from another, for example `StorageError — ; caused by: OperationalError`. Only the cause's type is logged, never its message (it can carry SQL parameters and personal data).
- **Breaking:** the temporary alerting route is now `GET /debug/test-error/`, with a trailing slash like every other route; the old path answers `307`. Plans 2 and 13 and the wiki use the new path.
- **Ruff now formats the Python code blocks inside markdown files** (code examples only, never prose).
- **Documentation:**
  - `docs/plans/15-upstream-autumn-2026.md`, the plan and step-by-step record, with its human checks; `docs/plans/10-profile-editing.md` rewritten to start after it.
  - `docs/plans/AGENTS.md`: commands are explained down to every flag and operator (1.1); everything a human check prints is readable (1.3); every file change is asked for once per TDD step and shown as a diff (1.5); transitive pins go in `[tool.uv] constraint-dependencies` (5.3).
  - Wiki: the connect-timeout setting (`settings-system.md`, `database.md`), the cause logging and `SqlaFlusher`'s error handling (`error-handling.md`, `transaction-management.md`), a "Request-body examples" section in `adding-a-rest-endpoint.md`, the updated `sign_up` code, and the CI coverage step (`version-control.md`, `running-tests.md`).
  - `README.md` and the roadmap mark this work and the P0 `pip-audit` item done.

### Fixed
- **Security: dependencies with known vulnerabilities.** `make pip-audit` reported 24 across `cryptography`, `msgpack`, `pip`, `pydantic-settings`, `pyjwt` and `starlette`; it now reports none.
- **Security: personal data and secrets in logs** (OWASP Logging Cheat Sheet):
  - A duplicate username, email or phone number (`409`) is re-raised `from None` by `SqlaFlusher`, so the SQLAlchemy error, whose message holds the new user's email, phone number and password hash, is never attached or logged; an unrecognised constraint clash logs only the constraint's name.
  - The engine's DEBUG log printed the full database connection string, password included, on every start (the dev stack runs at DEBUG); it now names only host, port and database.
- **Unhandled-error logs lost their traceback:** ruff 0.16's autofix turned `logger.exception(...)` into `logger.error(...)` in `exception_middleware.py`; it now passes `exc_info=exc`, with a regression test.

## [0.17.0] - 2026-10-07: Organizations close-out: delete, edit, mandatory description, public API reads

### Added
- **Deleting an organization:** `DeleteOrganization`, OWNER only, at `DELETE /api/v1/organizations/{organization_id}/` (`204`; an ADMIN or MEMBER gets `403`, an outsider `404`). `organization_memberships.organization_id` is `ON DELETE CASCADE`, so every membership and invitation goes in the same statement. New `OrganizationRepository.delete()`.
- **Describing and renaming an organization:**
  - A new `Description` value object (`src/app/core/common/value_objects/description.py`): trimmed, 1 to 1000 characters, line breaks and tabs allowed, other control characters rejected.
  - `Organization.description` is mandatory (decided by the human maintainer: "Every org needs to explain itself to the user"). New migration `1a001c1d415f` (`add_description_to_organizations`) adds it as `NOT NULL`, with no backfill, since nothing is deployed yet.
  - `UpdateOrganization`, ADMIN or higher, at `PATCH /api/v1/organizations/{organization_id}/`: a partial update of `name` and/or `description`. Both values are validated before either changes, and neither can be cleared.
  - `ListMyOrganizations` returns each organization's `description`, and `ListMyInvitations` its `organization_description`, so an invitee knows what they're being asked to join.
- **Organization reads on the public API:** `GET /public/v1/organizations/` and `GET /public/v1/organizations/{organization_id}/members/` (`src/app/inbound/http/public_api/organizations/`), authenticated by `X-API-Key`. They serve the same `ListMyOrganizations`/`ListOrganizationMembers` classes as the cookie routes, unchanged, and return the same JSON; `PublicApiProvider` gains `OrganizationReader`, `MembershipChecker`, `CurrentOrganizationService` and the two queries. Read-only on purpose: organization writes and `ListMyInvitations` stay on the cookie app until API keys can be scoped. Tests: `tests/integration/with_infra/api_keys/test_organization_reads.py`.
- **Dev-only DB seeding:** every seeded API key now has a fixed id and raw value (for example `ak_seed-peter-parker-valid`), so human checks paste a key straight into an `X-API-Key` header; new seeded keys for `wade-wilson` (the outsider) and `matt-murdock` (a pending invitee). Every seeded organization has a description.
- **Documentation:**
  - `docs/plans/9-organizations.md`: the close-out Steps 11 to 15, each with its human checks, and a user story for the public API reads.
  - Added `docs/plans/14-row-level-security.md`, the plan for enforcing Postgres Row-Level Security.
  - Wiki: `core-patterns/organizations.md`, `core-patterns/public-api.md`, `api-reference.md`, the three Data Models pages and `infrastructure-services/database.md` now cover deleting, editing, the description, the active-owner rule and the public API reads; `database.md`'s stale table and migration counts were corrected.

### Changed
- **Breaking:** `POST /api/v1/organizations/` now requires a `description`: leaving it out is `422`, a blank one `400`.
- **`make upd` dashboards:** a new `OPEN_DASHBOARDS` setting (`env.example`, read by the `Makefile` only) lists which dev dashboards to open, comma-separated, e.g. `docs,grafana,wiki`; empty opens none, and an unknown name is reported. `make open-dashboards` opens the same list. Every dashboard opens by default, as before.
- **Human checks:** everything a check prints is human-readable (`docs/plans/AGENTS.md` 1.3). Plan 9's commands print the status code on its own line, then the JSON through `python3 -m json.tool`, and no longer discard a response body the check asks you to read.
- **Documentation:** `README.md`'s TODO checklist and `docs/plans/0-production-readiness-roadmap.md` mark the public API organization reads done, and move organization name and description editing out of the profile-editing item (`docs/plans/10-profile-editing.md`), which keeps the user-profile part.

### Fixed
- **The last-owner rule counted deactivated owners:** `SqlaOrganizationRepository.count_owners()` counted accepted OWNER rows without checking the account was active, so with one of two owners deactivated, the other could leave or be demoted, leaving an organization nobody could log in to run. It now counts only active accounts. Regression tests in `test_sqla_organization_repository.py` and `test_membership_management.py`.

## [0.16.0] - 2026-10-01: Organizations (multi-tenancy) bounded context

### Added
- **Organizations:** A new, additive bounded context next to Identity (`User` is unchanged and knows nothing about it). `Organization` and `OrganizationMembership` entities (`src/app/core/common/entities/`), with `OrganizationRole` (`owner`/`admin`/`member`). A user can belong to many organizations, through one membership row per (organization, user), enforced by a unique constraint. New `organizations` and `organization_memberships` tables (two migrations: the tables, then `expires_at`), `OrganizationRepository`/`SqlaOrganizationRepository` and `OrganizationReader`/`SqlaOrganizationReader`.
- **Organization authorization:** A shared `MembershipChecker` port (`core/common/authorization/organization_ports.py`, `SqlaMembershipChecker`), `ORGANIZATION_ROLE_HIERARCHY`/`CanAccessOrganization` (`organization_permissions.py`), and `CurrentOrganizationService.require_role()`, reused by every organization-scoped use case. A caller without an accepted membership gets `404 Organization not found.`, never 403, so an outsider can't confirm an organization exists.
- **Organization use cases and routes** (`src/app/inbound/http/organizations/`, cookie-authenticated, under `/api/v1/organizations/`):
  - `CreateOrganization`: the creator becomes its OWNER in the same transaction.
  - `InviteOrganizationMember`: ADMIN or higher; only an OWNER can invite as OWNER.
  - `AcceptOrganizationInvitation` (idempotent) and `DeclineOrganizationInvitation`, for the invitee only.
  - `RemoveOrganizationMember`: leaving, removing someone else, or revoking a pending invitation.
  - `ChangeOrganizationMemberRole`.
  - The queries `ListMyOrganizations` (with each organization's accepted `member_count`), `ListOrganizationMembers` (usernames and roles only, never email or phone) and `ListMyInvitations`.

  New errors in `core/commands/organization_exceptions.py`, mapped per route: `UnknownInviteeError` (404), `CannotGrantOwnerRoleError` (403), `MembershipAlreadyExistsError` (409), `MembershipNotFoundError` (404), `InvitationExpiredError` (410), `CannotManageOwnerError` (403), `LastOwnerError` (409; an organization always keeps at least one accepted owner).
- **Invitation expiry:** Pending invitations expire after a new `ORGANIZATION_INVITATION_TTL_DAYS` setting (`OrganizationSettings.INVITATION_TTL_DAYS`, default `7`, at least `1`). Re-inviting over an expired invitation renews that same row instead of adding a second one.
- **Invitation email:** Inviting or renewing records an `OrganizationInvitationCreatedEvent`, handled by a new `"background"`-mode `SendOrganizationInvitationEmail`. Its outbox row is staged in the same transaction as the invitation, like the welcome email. It's registered in both `CoreProvider` and `WorkerProvider`.
- **Row-Level Security spike:** `tests/integration/with_infra/organizations/test_rls_spike.py` proves a transaction-local `app.current_organization_id` policy filters rows and fails closed when unset, and pins that superusers bypass RLS. No production RLS yet; it has its own roadmap item.
- **Dev-only DB seeding:** `scripts/seed_db.py` seeds four superhero organizations (Avengers, X-Men, Defenders, Daily Bugle) with fixed ids, every role, and pending and expired invitations, so the plan's human checks can be pasted as written.
- **Documentation:**
  - Added `docs/plans/9-organizations.md` (full design, steps, RLS spike findings, copy-pasteable human checks) and `docs/wiki/content/core-patterns/organizations.md`.
  - Added `docs/plans/AGENTS.md`, the working agreement between the human maintainer and AI coding agents.
  - Added the deferred plans `docs/plans/10-profile-editing.md`, `11-search.md` and `12-file-storage.md`.
  - Renumbered the Sentry plan to `docs/plans/13-sentry-error-tracking.md`.

### Fixed
- **Domain events on loaded entities:** Recording a domain event on an entity loaded from the database raised `AttributeError: ... has no attribute '_events'`, a 500, first hit by re-inviting over an expired invitation. SQLAlchemy never calls `Entity.__init__` when it loads a row, so a loaded entity had no event list. A new SQLAlchemy `load` listener on the `Entity` base class (`src/app/outbound/persistence_sqla/entity_load_events.py`, registered first in `map_tables()`) gives every loaded entity an empty `_events` list; the domain layer is unchanged. Regression test: `test_reinvite_over_an_expired_invitation_renews_the_row_loaded_from_the_database`.

### Changed
- **Documentation:**
  - `README.md`'s TODO checklist and `docs/plans/0-production-readiness-roadmap.md`'s matching checklist line and narrative section marked done.
  - New roadmap and README items: enforcing Postgres RLS, organization queries on the public API, scoped API keys, profile editing, search and file storage.
  - Every plan's "Human checks" section was brought to one standard (`docs/plans/AGENTS.md` 1.3): exact commands with no placeholders, each check logging in its own users, a Why line, proof of every assumption, and every id named.

## [0.15.0] - 2026-09-20: API-key email/username identifier and per-user key limit

### Added
- **API Keys:** `IssueApiKey` now accepts either a username or an email via a renamed `IssueApiKeyRequest.identifier` field, auto-detected by a new shared `resolve_username_or_email` helper (`src/app/core/common/value_objects/identifier.py`) — the same try-`Email`-then-`Username` pattern `LogIn._resolve_identifier` already uses for the private app's login, but pulled into a standalone function rather than editing `log_in.py` itself. Added `UserFinder.find_by_email`/`SqlaUserFinder.find_by_email` to support the email path.
- **API Keys:** Added a per-user limit on active (non-revoked) API keys, configurable via a new `API_KEY_MAX_PER_USER` env var (`ApiKeySettings`, default `10`). Exceeding the limit raises a new `ApiKeyLimitExceededError`, mapped to `409 Conflict` on `POST /public/v1/api-keys/`. Revoking a key frees up a slot — this is not a lifetime cap. Added `ApiKeyRepository.count_active_for_user`/`SqlaApiKeyRepository.count_active_for_user` (a plain `COUNT` excluding revoked keys).

### Fixed
- **Pre-commit:** Removed the `wiki-build` hook from `.pre-commit-config.yaml`. It ran `make wiki-build` after `git add .` had already staged the working tree, so any wiki content the hook regenerated (`docs/wiki/generated/*.md`) landed as an untracked/modified-after-commit diff instead of being included in the commit — a confusing failure mode with no clean fix short of always remembering to run `make wiki-build` by hand before staging. `make wiki-build` still exists and works exactly as before; it's just no longer run automatically. Updated `README.md`'s "Pre-commit Hooks Summary" table and the wiki pages that documented it as a git hook (`development-guide/version-control.md`, `development-guide/makefile-commands.md`, `getting-started/quick-start-docker.md`, `testing/running-tests.md`) to match.

## [0.14.0] - 2026-09-19: Public API with API-key authentication

### Added
- **Public API:** A second, always-reachable HTTP surface mounted at `/public` on the same process as the private app (`src/app/main/run_public_api.py`), with its own Dishka container (`PublicApiProvider`, `src/app/main/ioc/public_api.py`) and its own always-on docs (`/public/docs`/`/public/redoc`, reachable regardless of `ENVIRONMENT`, unlike the private app's dev-gated `/docs`). `docker-entrypoint.sh`'s `start` case now boots `app.main.run_public_api:make_app_with_public_api` instead of `app.main.run:make_app` — a one-line swap, since that factory composes the existing, unmodified `make_app()` with the new public sub-app by addition only. Starlette's `Mount` doesn't forward the ASGI lifespan protocol to a mounted sub-app, so `make_app_with_public_api()` also composes both apps' lifespans explicitly.
- **API Keys:** A new `ApiKey` domain entity (`src/app/core/common/entities/api_key.py`) with revocation/expiry rules and a `use_count`/`last_used_at` usage-analytics footprint, issued/listed/revoked via new `IssueApiKey`/`ListApiKeys`/`RevokeApiKey` use cases plus a `GetApiKeyUsageStats` query. The raw key is shown exactly once at creation (`POST /public/v1/api-keys/`, no auth dependency — proves who you are via username/password in the body, mirroring `LogIn`'s shape) and only its HMAC-SHA256 hash (`HmacSha256ApiKeyHasher`) is ever persisted. `ApiKeyIdentityProvider`/`ApiKeyAccessRevoker` implement the existing `IdentityProvider`/`AccessRevoker` ports, so none of `core`'s authorization logic needed to change to support a second identity mechanism. New `api_keys` table (migration `2026-09-14_232404_add_api_keys_table.py`), `ApiKeyRepository`/`SqlaApiKeyRepository`, `ApiKeyReader`/`SqlaApiKeyReader`.
- **Shared `GetOwnProfile`:** `CoreProvider` now also binds `GetOwnProfile` (`src/app/main/ioc/core.py`) — completely unmodified, the concrete proof that `CurrentUserService` fully abstracts over identity mechanism, since the exact same class serves both the private app's cookie-authenticated `/api/v1/account/profile/` and the public app's API-key-authenticated `/public/v1/account/profile/`.
- **Deliberate omission:** No password-change endpoint on the public API — auditing this API's own use cases showed only key-issuance ever needs a password, and letting a leaked API key change the account's master login password would be a larger privilege than an API key should carry.
- **Dev-only DB seeding:** `scripts/seed_db.py` gained 5 superhero accounts specifically for public-API testing (Peter Parker, Tony Stark, Natasha Romanoff, Diana Prince, Bruce Wayne) plus a paired `SEED_API_KEYS` list — 3 valid, 2 already-expired — mirroring `IssueApiKey`'s own hash/prefix construction exactly, so manual testing of both the "key works" and "key expired" paths never requires issuing a key by hand first. Each seeded key's raw value is logged once at seed time, same reasoning as the plaintext passwords already in `SEED_USERS`.
- **Makefile:** Added `make ps` and `make logs` (`service=<name>`/`tail=<n>` optional), both wrapping the project's own `$(DOCKER_COMPOSE)` alias — a bare `docker compose ps`/`logs` silently targets Docker's own default project (derived from the current directory name) rather than the one `make upd` actually started under `PROJECT_NAME`/`APP_SERVICE_NAME`, showing nothing. `open-dashboards` now also opens `/public/docs` alongside the private app's `/docs`.
- **Documentation:** Added `docs/plans/8-public-api-key-auth.md` (full design, every step, every issue found and fixed) and `docs/wiki/content/core-patterns/public-api.md`. Updated `main-composition-root.md`, `dependency-injection.md`, `api-reference.md`, `docker-development.md`, `quick-start-local.md`, and `infrastructure-services/database.md` to reflect the new process/container/table. Added `make ps`/`make logs` rows to `makefile-commands.md`. Added two deferred, not-yet-started planning docs surfaced by this work: `docs/plans/9-organizations.md` (an additive multi-tenancy bounded context, explicitly sequenced to follow this feature) and `docs/plans/10-sentry-error-tracking.md` (cross-linked from `docs/plans/2-observability.md`'s own "Free/local vs. paid/cloud" section, which had already anticipated this exact gap).

### Fixed
- **Swagger/OpenAPI:** None of the public API's authenticated routes (`account/profile.py`, `api_keys/list_api_keys.py`, `revoke_api_key.py`, `get_api_key_usage_stats.py`) documented the `X-API-Key` header at all — `ApiKeyIdentityProvider` reads it straight off the raw `Request` object, which FastAPI's OpenAPI generation can't see, so Swagger rendered no way to authorize a call (a real caller got a genuine, but confusing, 401 with nowhere obvious to put a key). Fixed by adding a documentation-only `Depends(APIKeyHeader(name=API_KEY_HEADER_NAME, auto_error=False))` to each route, mirroring the private app's existing `APIKeyCookie` declarations exactly — `ApiKeyIdentityProvider` stays the sole source of real 401s. Added a regression test (`test_authenticated_routes_document_api_key_header`) asserting the OpenAPI schema's `components.securitySchemes`/per-operation `security` fields actually document it.
- **Dev-only DB seeding:** `User` and `ApiKey` have no SQLAlchemy `relationship()` between them (`api_key.py` maps `user_id` as a plain FK column), so the unit-of-work had no declared ordering dependency between the two mapped classes — combined with `autoflush=False`, a single flush at `session.commit()` was emitting the `api_keys` `INSERT`s before the `users` `INSERT`s every time, tripping the foreign-key constraint on every `make upd`. Fixed with an explicit `await session.flush()` in `seed_db.py`'s `main()` between the two seeding loops, forcing every user row to exist before any `ApiKey` row is built to reference one.

### Changed
- **Documentation:** `README.md`'s TODO checklist and `docs/plans/0-production-readiness-roadmap.md`'s matching checklist line and narrative section marked done.

## [0.13.0] - 2026-09-11: Password policy hardening, email login, and dev-only DB seeding

### Added
- **Password policy:** `RawPassword.MIN_LEN` raised from 6 to 12 (NIST 800-63B floor), a new `MAX_LEN = 128` added, and a composition rule requiring at least one letter, one digit, and one special character from an allowlist (`RawPassword.SPECIAL_CHARS`) — a deliberate choice made despite NIST/OWASP not actually recommending forced composition, since length/composition checks are pure and synchronous (no external dependency or added latency on the auth path, unlike a HaveIBeenPwned-style breach-list check, which was considered and deferred for that reason).
- **Email login:** `LogIn` now accepts either a username or an email via a renamed `LogInRequest.identifier` field, auto-detected (`LogIn._resolve_identifier` tries `Email` first, falling back to `Username`) instead of a `LOGIN_METHOD` env var, so no deploy-time config has to stay in sync with the frontend. Added `AuthSqlaUserTxStorage.get_by_email`, a near-copy of the existing `get_by_username`. Session/token issuance is unaffected — JWT/`AuthSession` are keyed on the internal `UserId`, never on username or email.
- **Dev-only DB seeding:** Added `scripts/seed_db.py`, seeding ~10 test user accounts (superhero civilian identities, a mix of `user`/`admin`/`super_admin` roles, each with a differently-composed valid password) when `SEED_DB_WITH_TEST_DATA=true` and `ENVIRONMENT` isn't `production`, wired into `docker-entrypoint.sh`'s `start` case right after migrations run — idempotent, so repeated `make upd` runs skip already-seeded usernames instead of erroring. Reuses `make_app()`'s dishka container for a fully-wired `UserService`/session rather than hand-rolling settings/DI, mirroring the pattern `tests/integration/with_infra/conftest.py` already uses for the same purpose. `super_admin` seeding works around the fact that no code path in the app can otherwise create one (`UserService.create_user`'s `role.is_system` guard) — the same override-the-role-after-create technique `tests/integration/with_infra/factories.py::create_super_admin_with_password` already used.
- **Documentation:** Added `docs/plans/7-password-policy-and-email-login.md`. Added a short mention of `scripts/seed_db.py` to `docs/wiki/content/getting-started/quick-start-docker.md`.

### Fixed
- **Makefile:** `open-dashboards` had every dashboard URL hardcoded to its default port (e.g. `http://localhost:3000` for Grafana), so overriding a port like `GRAFANA_PORT` in `.secrets` correctly changed the running container's port but silently left the auto-opened browser tab pointed at the stale default. Added six new port variables (`UVICORN_PORT`, `ADMINER_PORT`, `GRAFANA_PORT`, `PROMETHEUS_PORT`, `FLOWER_PORT`, `REDIS_COMMANDER_PORT`), read from `env.example`/`.secrets` the same way `WIKI_PORT` already was, and `open-dashboards` now opens every URL using the actual configured port.

### Changed
- **Documentation:** `docs/plans/0-production-readiness-roadmap.md`'s two matching checklist lines and narrative paragraphs marked done.

## [0.12.0] - 2026-09-08: Inbound CLI adapter for admin/ops user management

### Added
- **CLI:** Added `src/app/main/cli/` (`python -m app.main.cli`, or `make cli-up args="..."` / `make cli args="..."`), a terminal adapter reusing the exact same `core` interactors HTTP already calls, with no FastAPI involved — genuinely useful for cron jobs, one-off data seeding, and admin/ops actions run directly on a server. All 7 `users` subcommands are implemented: `list`, `create-user`, `set-user-password`, `grant-admin`, `revoke-admin`, `activate-user`, `deactivate-user`.
- **CLI identity:** The CLI prompts for `--username`/`--password` (or reads `APP_CLI_USERNAME`/`APP_CLI_PASSWORD`, mirroring `psql`'s `PGPASSWORD` precedent) and verifies real credentials via a new `CliIdentityProvider` (`src/app/main/cli/identity_provider.py`), implementing the same `IdentityProvider` port HTTP's `AuthSessionIdentityProvider` implements — no new authorization logic needed, since every `core` command already calls `current_user_service.get_current_user()` → `authorize(...)` regardless of transport. Added a small, CLI-owned `UserFinder` port (`src/app/core/common/ports/user_finder.py`) and `SqlaUserFinder` adapter (`src/app/outbound/adapters/sqla_user_finder.py`), rather than reaching into `auth_ctx`'s username lookup and violating the `auth-ctx` import-linter contract.
- **CLI DI:** Added `CliProvider` (`src/app/main/cli/provider.py`), a near-duplicate of `CoreProvider` following the exact same "independent provider set" precedent the Celery worker's `WorkerProvider` already established — neither may declare anything that transitively needs a Starlette `Request`, which Dishka validates for the whole graph at container-build time. Added `CliAccessRevoker` (`src/app/main/cli/access_revoker.py`) for the same reason, wrapping `AuthSessionSqlaTxStorage`/`AuthSqlaTransactionManager` directly instead of going through `AuthService` (which needs a `Request`).
- **Makefile:** Added `make cli-up args="..."` (idempotent `docker compose up -d --wait`, then execs the command — safe to run any time, including the first) and `make cli args="..."` (skips the bring-up step, for fast repeated invocations once the stack's already running). Both wrap `docker compose exec app python -m app.main.cli $(args)`, keeping this project's standing convention of never invoking `docker`/`docker compose` directly outside a `make` target.
- **Dependencies:** Added `click` (exact-pinned).
- **Wiki:** Added `docs/wiki/content/core-patterns/inbound-cli.md`, covering invocation, the identity model, all 7 subcommands, error handling, and the CliRunner-vs-real-subprocess testing distinction.
- **Testing:** `tests/integration/with_infra/cli/` covers every subcommand's happy path and the interactor's real exception cases via `click.testing.CliRunner`, plus a real-subprocess reproduction (`subprocess.run([sys.executable, "-m", "app.main.cli", ...])`) for `list`/`create-user` specifically, proving the actual `python -m app.main.cli` entrypoint (a genuine separate OS process, a real hidden `getpass` prompt) works end to end, not just the in-process `CliRunner` path.

### Changed
- **Documentation:** `README.md`'s TODO checklist and `docs/plans/0-production-readiness-roadmap.md`'s matching line marked done, with the path corrected to `src/app/main/cli/` (both originally said `src/app/inbound/cli/`, the path an earlier draft of the plan used before it was found to violate the `clean-architecture` import-linter contract). Added a new roadmap entry documenting, as a deliberate, not-yet-started follow-up, a composition-root pattern (`main` importing factory functions from `inbound`, rather than the reverse) that would let both the CLI and the Celery worker move under `inbound/` together.

### Fixed
- **CLI verification path:** A manual run via `uv run python -m app.main.cli` directly on the host silently produced no output at all, for both correct and incorrect credentials, while every automated `CliRunner`/real-subprocess test (run inside the `app` container's own environment) passed — almost certainly a host `.env`/DB-connectivity mismatch. `make cli-up`/`make cli` route through the already-known-good `app` container instead, closing off the untested host path entirely.

## [0.11.0] - 2026-08-31: One-shot wiki pipeline and doc-accuracy fixes

### Added
- **Makefile:** Added `make wiki-full`, chaining `test-docker` → `wiki-generate` → `mkdocs build` → `mkdocs serve` into a single command, instead of running the full integration suite, the dependency-graph/complexity regeneration, and the wiki build/serve as separate one-off commands. Documented in `README.md` and `docs/wiki/content/development-guide/makefile-commands.md`, including the previously-undocumented `wiki-generate` target itself.

### Changed
- **Wiki:** `docs/wiki/content/development-guide/version-control.md` now quotes the four `README.md` "How to Commit" commands verbatim, each linked to its source line, instead of only showing them abbreviated inside a Mermaid diagram — the diagram had also silently added an inferred `git push` step that isn't part of the documented protocol.

### Fixed
- **Wiki tooling:** `scripts/wiki/dependency_graph.py`'s `build_app_graph()` called `grimp.build_graph()` without a `cache_dir`, so it defaulted to writing an on-disk import-scan cache under `./.grimp_cache` (relative to the current working directory). The `app`/`worker` containers bind-mount this repo over `/code` (`docker-compose.yml`), which keeps the host's file ownership instead of the image's `runner` user, so that cache write failed with `PermissionError` under `make test-docker` — breaking `tests/unit/main/wiki_tools/test_dependency_graph.py` in Docker even though it passed locally. Fixed by passing `cache_dir=None`, disabling caching for this one-shot generator/test.

## [0.10.0] - 2026-08-28: Self-hosted documentation wiki

### Added
- **Wiki:** Added a self-hosted MkDocs + Material documentation site (`docs/wiki/`, `mkdocs.yml` at the repo root). `docs_dir` splits content from style/config: `content/` holds every section page, `images/`/`stylesheets/`/`overrides/` sit alongside it — except `index.md`, which stays directly under `docs/wiki/` since MkDocs only maps a page to the site root (`/`) when its source file sits at the top of `docs_dir`. `overrides/partials/nav.html` is a `theme.custom_dir` override of Material's own template (copied verbatim, one line changed) so the primary sidebar's title reads "Table of Contents" instead of the site name. Two pages are written so far — Overview (architecture, a capability table, and a Mermaid container-topology diagram) and Getting Started → Quick Start with Docker / Quick Start Locally — the rest of the ~48-page structure exists as scaffolded placeholders.
- **Wiki tooling:** Added `make wiki` (`mkdocs serve`, live-reload, on `WIKI_PORT`) and `make wiki-build` (one-shot static build to `site/`, now gitignored). Added a dev-only `wiki` Compose service (`development` profile, same gating as `grafana`/`adminer`) that serves the same live wiki inside `make upd`, reusing the existing `app`/`worker` Dockerfile rather than a new image.
- **Pre-commit:** Added a `wiki-build` hook that fails the commit if the wiki doesn't build cleanly — the same "catch it on the host, before it ships" role `code-check`/`pip-audit` already play, rather than tying a wiki build to `make upd`'s startup path.
- **Dependencies:** Added `mkdocs`, `mkdocs-material`, `mkdocs-mermaid2-plugin`, `mkdocs-include-markdown-plugin`, and `radon` to the `dev` dependency group (`radon` for a planned future complexity-report generator, not yet built).

### Changed
- **Documentation:** `env.example` now documents, right at `POSTGRES_HOST`/`REDIS_HOST`, why those two settings must never also be set in `.secrets` — found and reproduced while writing the wiki's "Quick Start Locally" page: `.secrets` is appended after `scripts/makefile/local_env.sh` rewrites these two values to `127.0.0.1` for the local (non-Docker) path, so a stale `.secrets` copy of either silently undoes that rewrite, and `alembic`/the app fail to resolve `db_pg` even though `make upd-local` itself reports success.
- **Documentation:** `docs/plans/0-production-readiness-roadmap.md`/`README.md` gained a new, more concrete tracked issue: `docker compose down`/`stop` can fail to remove `worker`/`redis` entirely, not just occasionally need a second run — confirmed via `make test-docker`'s own teardown leaving both containers running 12+ minutes later, recoverable only with `docker kill`. Not fixed yet; logged with full diagnostic detail (matching labels, clean exit code, no restart-loop) for whoever picks it up.

## [0.9.0] - 2026-08-27: Environment-aware deployment gating and service-name centralization

### Added
- **Environment setting:** Added `ENVIRONMENT` (`development`/`production`), replacing a build arg that was previously hardcoded to always install dev dependencies. Strictly validated — `scripts/makefile/docker_env.sh`/`local_env.sh` and the `Dockerfile` all hard-error on anything other than exactly `development` or `production`, rather than silently treating a typo as one or the other.
- **Service name setting:** Added `APP_SERVICE_NAME`, now driving the Compose project name (and therefore every container name), Promtail's own-project log filter (via its native `-config.expand-env`), and — via a new template-and-generate mechanism (`prometheus.yml.template`, `dashboards.yml.template`, `app-overview.json.template`, generated into real, gitignored files by the same scripts that generate `.env`) — Prometheus's `job_name`, Grafana's provisioning display name, and the `app-overview.json` dashboard's title, tags, and PromQL queries.
- **Dev-only tooling gating:** `grafana`, `prometheus`, `loki`, `promtail`, and `adminer` now require `ENVIRONMENT=development` to start at all (a new `development` Compose profile); `flower`/`redis-commander` require both that and `CELERY_ENABLED=true` (a new `celery-development` profile). Neither Prometheus nor Loki has built-in authentication, so this closes an exposure that previously existed even on a production deployment. `make upd`'s auto-opening of dashboard tabs in the browser is likewise skipped outside `development`.
- **Swagger UI gating:** Added `AppSettings.ENVIRONMENT` (read via `validation_alias`, bypassing the `APP_`-prefix convention every other setting uses, since this is the same bare variable Compose/Make/Docker already read). `/docs` and `/redoc` are only reachable when `ENVIRONMENT=development`; `/openapi.json` stays reachable in both, so the schema can still be imported into an API client for testing without exposing the interactive browser UI.
- **Ports:** Added `PROMETHEUS_PORT`/`GRAFANA_PORT`/`LOKI_PORT`/`ADMINER_PORT`, and gave every Compose port mapping (including the five that already existed) a `${VAR:-default}` fallback, so a missing or malformed `.env` value degrades to the original working port instead of producing an invalid mapping.
- **Documentation:** Added `docs/plans/0-production-readiness-roadmap.md` (a prioritized backlog for taking this template to production) and `docs/plans/5-self-hosted-docs-wiki.md` (a fully scoped plan for a self-hosted, no-third-party documentation site). Added `README.md` instructions for generating `JWT_SECRET`/`PASSWORD_PEPPER` via Python's `secrets` module.

### Changed
- **Documentation:** Renumbered `docs/plans/*.md` `0-` through `5-` (the roadmap as the overarching `0-`, each implementation plan numbered by the order it was actually built), with every cross-reference across the codebase updated to match.

### Fixed
- **Docker build:** `docker-compose.yml`'s `app`/`worker` build args were hardcoded to always install dev dependencies regardless of deployment target — now read `${ENVIRONMENT:-development}`.
- **Test stack:** `make test-docker` broke (`pytest: not found`) whenever `.secrets` had `ENVIRONMENT=production` set for testing production-gating behavior manually, since the test runner's own image inherited that and was built without dev dependencies. `docker-compose.test.yml` now forces `ENVIRONMENT=development` for the test stack's own `app`/`worker` build, independent of `.secrets`.
- **Observability dashboard:** Introducing `APP_SERVICE_NAME` would have silently broken `app-overview.json`'s PromQL queries the moment it diverged from the app's old hardcoded metric-namespace default, since `main/setup.py`'s `Instrumentator(metric_namespace=...)` derives the real metric prefix from the same setting. Caught before release and fixed with a separately-normalized (hyphens → underscores) template placeholder for the queries, distinct from the raw value used for the dashboard's title/tags.

## [0.8.0] - 2026-08-26: Transactional outbox for background event dispatch

### Added
- **Transactional Outbox:** Added `OutboxRepository` port and `SqlaOutboxRepository`/`OutboxMessage` adapters, backed by a new `event_outbox` table (migration `2026-08-21_151755_add_event_outbox_table.py`). `HybridEventDispatcher.stage()` now writes one outbox row per (event, `"background"` handler) pair in the *same* database transaction as the domain change, before commit — closing the dual-write gap where a crash between commit and Celery publish could silently drop an event. A new `app.main.worker.outbox_drain_loop` polls for pending rows on a configurable interval (`CELERY_DRAIN_OUTBOX_INTERVAL_SECONDS`) and relays them to Celery, optionally retaining processed rows (`CELERY_OUTBOX_RETAIN_AFTER_RELAY`). Documented in `docs/plans/4-transactional-outbox.md`.
- **Multi-recipient email:** `EmailSender.send()` now takes `to_emails: Sequence[str]` plus optional `cc_emails`/`bcc_emails`, replacing the old single `to_email`/`to_name` pair. `ALERT_TO_EMAILS`/`ALERT_CC_EMAILS`/`ALERT_BCC_EMAILS` (comma-separated) replace `ALERT_TO_EMAIL`/`ALERT_TO_NAME`.
- **Testing:** `tests/smoke/test_celery_broker.py` gained `test_outbox_row_gets_drained_by_the_real_workers_own_loop`, proving a real, separately-running worker container's own drain loop (not just a producer publishing directly) notices and relays a pending row end-to-end, including verifying it lands correctly in Postgres afterward.
- **Documentation:** Added `docs/plans/0-production-readiness-roadmap.md`, a prioritized backlog of gaps between this template's current state and a real production deployment (auth hardening, secrets/TLS/backups, multi-tenancy considerations, the hardcoded app-name cleanup below, etc.).

### Changed
- **Documentation:** Renamed `docs/implementation-plans/` to `docs/plans/` for a simpler path.

### Fixed
- **Event Dispatch:** `CreateUser`/`SignUp` each called `user.collect_events()` twice — once for `stage()`, once for `dispatch()` — but `collect_events()` drains the entity's event list on every call, so `dispatch()` always received an empty list. This was invisible with `CELERY_ENABLED=true` (`dispatch()` only runs `"sync"`-mode handlers there, and none are registered), but silently broke the `CELERY_ENABLED=false` inline-fallback path: `"background"`-mode handlers like `SendWelcomeEmail` never ran at all, so no email was sent with Celery disabled. Both commands now collect events once and reuse the same list for both calls.
- **API Docs:** `/debug/test-error` had its Swagger tag set both via `include_router(..., tags=["debug"])` and again on the route decorator (`tags=["Debug"]`); FastAPI concatenates rather than overrides tags from the two sources, so the operation carried both and appeared twice in the docs UI. The tag now lives in exactly one place.
- **Test Isolation:** A unit test asserting `CELERY_ENABLED`'s default only cleared the process environment variable, not the `.env` file `load_celery_settings()` also reads directly, so it silently depended on `.env` coincidentally matching the field default. The integration test suite's shared app fixture likewise never pinned `CELERY_ENABLED`, so its outbox-staging assertions silently depended on the ambient `.env`/`.secrets` value rather than the Celery-enabled code path they exist to test. Both are now isolated from ambient configuration explicitly. The real-worker smoke test's wait budget and outcome assertion similarly now derive from the actually configured `CELERY_DRAIN_OUTBOX_INTERVAL_SECONDS`/`CELERY_OUTBOX_RETAIN_AFTER_RELAY` instead of assuming their defaults.

## [0.7.0] - 2026-08-20: Celery + Redis background event dispatch with per-handler control

### Added
- **Domain Events:** `DomainEvent` gained `to_payload()`/`from_payload()` for JSON serialization (`datetime`, `NewType`-over-`UUID`, plain scalars), letting events cross the process boundary to a Celery worker.
- **Ports:** `EventHandler` now declares a required `DISPATCH_MODE: ClassVar[Literal["sync", "background"]]` per handler, replacing the old single global toggle with per-handler control.
- **Adapters:** Added `HybridEventDispatcher`, which awaits `"sync"` handlers inline and publishes `"background"` handlers to Celery by task name. Also added the `build_celery_app` factory and `event_serialization` helpers (`dotted_path`/`import_from_dotted_path`).
- **Worker Process:** New `src/app/main/worker/` composition root for the Celery worker — `loop_runtime` (one persistent asyncio loop per worker process, avoiding "Future attached to a different loop"), `container` (a per-task Dishka `Scope.REQUEST` container over a process-lifetime `Scope.APP` container), `celery_app`, `tasks` (`app.events.dispatch_handler`), and an independent `WorkerProvider` declaring only what registered handlers actually need.
- **Configuration:** Added `RedisSettings` and `CelerySettings` (including `CELERY_ENABLED`, for a Celery-less deployment fallback that runs every handler inline instead), replacing `EventSettings`.
- **Infrastructure:** Added `redis`, `worker`, and `flower` (Celery task monitoring dashboard) services to `docker-compose.yml`, gated behind a `celery` Compose profile derived automatically from `CELERY_ENABLED`. Added `redis-commander` for browsing the actual Redis broker/result-backend contents directly.
- **Testing:** Added a real-broker smoke test (`tests/smoke/test_celery_broker.py`) proving the actual producer→broker→consumer wiring end to end, on top of infra-free unit tests and eager-mode integration tests.
- **Documentation:** Added `docs/implementation-plans/celery-redis-events.md`, documenting the full design plus every issue found and fixed during real `make test-docker`/manual verification runs.

### Changed
- **Event Dispatch:** Migrated `SendWelcomeEmail` to `DISPATCH_MODE = "background"`; it now runs in a real Celery worker process instead of via `asyncio.create_task()`, removing the prior risk of a dropped event on deploy or crash.
- **Docker Compose:** `app` no longer strictly depends on `redis` at startup, so it stays skippable when Celery is disabled.

### Removed
- **Adapters:** Removed `SyncEventDispatcher` and `BackgroundEventDispatcher`, replaced by `HybridEventDispatcher`.
- **Configuration:** Removed the old `EventSettings.DISPATCH_MODE` global env-var toggle.

## [0.6.0] - 2026-08-14: Observability stack with metrics, logs, and alerting

### Added
- **Observability Stack:** Integrated Prometheus, Grafana, Loki, and Promtail via Docker Compose for comprehensive application monitoring and log aggregation.
- **Metrics:** Added `/metrics` endpoint using `prometheus-fastapi-instrumentator` to expose HTTP metrics (request counts, latency histograms, error rates) and custom counters for unhandled exceptions.
- **Structured Logging:** Implemented `JsonFormatter` for structured JSON logging output, configurable via `APP_LOG_FORMAT` environment variable (json/human). Logs include contextual fields like `exception_type`, `path`, `method`, and user information.
- **Alerting:** Added email alerting for unhandled 5xx server errors with rate limiting per exception type via `AlertCooldown` dataclass. Alerts include user context (username, email, phone_number) when authenticated, or anonymous/unknown status otherwise.
- **Configuration:** Added `AlertSettings` with `ALERT_ENABLED`, `ALERT_TO_EMAIL`, `ALERT_TO_NAME`, and `ALERT_COOLDOWN_S` environment variables for alert configuration.
- **Docker Infrastructure:** Added Prometheus, Grafana, Loki, Promtail, and Adminer services to `docker-compose.yml` with automatic provisioning of datasources and dashboards.
- **Testing:** Added comprehensive unit tests for alert cooldown logic and email building, plus integration tests for metrics endpoint, exception counting, email alerting, and rate limiting.
- **Debug Endpoint:** Added `/debug/test-error` endpoint (tagged in Swagger UI) for manual testing of error handling and alerting functionality.

### Changed
- **Exception Handling:** Converted the global exception handler from `@app.exception_handler(Exception)` to a pure ASGI middleware (`GlobalExceptionMiddleware`). This resolves the duplicate traceback logging issue caused by Starlette's `BaseHTTPMiddleware` re-raising exceptions, and correctly integrates user context resolution via `CurrentUserService` for logs and email alerts.
- **Docker Compose:** Modified `make upd` to automatically open observability dashboards (Grafana, Prometheus, Adminer) in the browser after startup.

## [0.5.0] - 2026-08-05: Event dispatcher configuration and logging improvements

### Added
- **Configuration:** Added `EVENT_DISPATCH_MODE` environment variable to dynamically toggle between synchronous and background asyncio event dispatchers at runtime without code changes.
- **Observability:** Replaced standard logging strings with a custom `HumanReadableFormatter`. Injects severity-based emojis (🐛, ℹ️, ⚠️, ❌, 🚨), ANSI color codes, and extra line spacing to drastically improve developer experience when reading server logs.
- **Documentation:** Updated the `README.md` to formally adopt the GitHub CLI (`gh pr`) PR-and-squash workflow, replacing the manual local merge instructions.

## [0.4.0] - 2026-08-05: Domain events and background email dispatching

### Added
- **Domain:** Introduced the `DomainEvent` base class and `UserRegisteredEvent`. Upgraded the base `Entity` class to safely record and flush transient domain events.
- **Architecture:** Implemented the Publish-Subscribe pattern to strictly decouple secondary side-effects (like emails) from core business logic transactions.
- **Ports:** Added `EventHandler`, `EventDispatcher`, and `EmailSender` interfaces to the application core.
- **Adapters (Background Processing):** Created `BackgroundEventDispatcher`, which utilizes `asyncio.create_task` to fire off event handlers concurrently without blocking the main HTTP response. Added `SyncEventDispatcher` for sequential execution (ideal for testing).
- **Adapters (Email):** Created `SmtpEmailSender` (powered by `aiosmtplib` with smart TLS/STARTTLS port negotiation) for production, and `ConsoleEmailSender` for local development.
- **Use Cases:** The `SignUp` and `CreateUser` commands now dispatch a `UserRegisteredEvent` immediately after the primary database transaction successfully commits.
- **Event Handlers:** Added a `SendWelcomeEmail` subscriber that listens for `UserRegisteredEvent` and dispatches an onboarding email in the background.
- **Configuration:** Added comprehensive `EMAIL_*` environment variables. Documented and enforced the `.secrets` file orchestration for overriding local variables without committing them to version control.

## [0.3.0] - 2026-07-30: User contact information fields

### Added
- **Domain:** Added `email` and `phone_number` fields to the `User` domain entity as mandatory parameters.
- **Value Objects:** Added `Email` value object with regex validation and `PhoneNumber` value object for South African numbers with normalization logic.
- **Database:** Added `email` and `phone_number` columns to the `users` table with unique constraints (`uq_users_email`, `uq_users_phone_number`).
- **API:** Updated `CreateUserRequest` DTO to include mandatory `email` and `phone_number` fields.
- **API:** Updated sign-up endpoint to require `email` and `phone_number` in the request payload.
- **Query Model:** Updated `UserQm` to include `email` and `phone_number` fields for read operations.
- **Exceptions:** Added `EmailAlreadyExistsError` and `PhoneNumberAlreadyExistsError` for uniqueness constraint violations.
- **Adapters:** Updated `SqlaFlusher` to map new constraint violations to application exceptions.
- **Adapters:** Updated `SqlaUserReader` to select and map `email` and `phone_number` columns.
- **Handlers:** Updated `LogIn` handler to return `email` and `phone_number` in the response.
- **Tests:** Updated all unit and integration tests to include `email` and `phone_number` in test payloads and assertions.

### Changed
- **Factories:** Updated test factories to generate unique phone numbers using random digit generation instead of UUID hex to ensure valid South African number format.

## [0.2.0] - 2026-07-27: Authentication API enhancements and session security patch

### Added
- **API (Auth):** The `/api/v1/account/signup/` and `/api/v1/account/login/` endpoints now return a sanitized `UserQm` profile (DTO) in the JSON response body instead of an empty payload. This provides frontends (like Angular/React) with immediate access to the authenticated user's ID, username, and role.
- **Tests:** Added explicit integration test assertions in `test_log_in.py` and `test_sign_up.py` to verify the schema of the new DTO response and guarantee that sensitive fields (like `password_hash`) are never leaked.

### Changed
- **API (Auth):** Changed HTTP status code for successful signup and login from `204 No Content` to `200 OK`.
- **Integration Tests:** Updated `tests/integration/with_infra/authentication.py` and test suites to expect `200 OK` rather than `204 No Content`.

### Fixed
- **Security:** Patched a severe session invalidation flaw. The `ChangePassword` handler now forcefully revokes all active database sessions and terminates the local cookie whenever a user changes their password, preventing compromised sessions from remaining active.
- **Data Serialization:** Fixed a bug where Domain Value Objects (`Username` and `UtcDatetime`) were improperly serialized in the API response as string representations (e.g., `Username('name')`) and nested dictionaries. The DTO mapping now correctly extracts the underlying `.value`.

## [0.1.0] - 2025-01-01: Initial project scaffold and core authentication module

### Added
- Initial project scaffolding using Domain-Driven Design, Clean Architecture, and Test-Driven Development principles.
- User management module with basic RBAC (`admin`, `user`).
- Authentication via `HttpOnly` cookies and JWT sessions.
- Dependency Injection architecture using `Dishka`.
- Database integration using `SQLAlchemy` and `Alembic`.
