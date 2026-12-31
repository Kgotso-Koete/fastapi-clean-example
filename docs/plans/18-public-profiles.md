# 18. Public profiles: an organization's or a person's profile, open to anyone who has no account

> **Status: built and tested on 2026-12-31; the human checks passed (the human maintainer, 2026-12-31); not committed.** Written, built and tested by the AI agent on autopilot, at the human maintainer's request (2026-12-31): "go ahead and create the user stories. Do not wait for me ... then ... create the plan ... then actually go and execute the code, continue with the design, build, test process without me ... make a note of all the design and architecture questions ... make a decision on those, and then we will refactor later". So every decision below was taken by the agent, not by the human maintainer, and each is listed with its reason and the alternative it passed over, for the human maintainer's review ("Decisions taken on autopilot").
>
> **Order of work** (Clause 6.13): a skateboard first, an organization's public profile, from making it public to a visitor reading it (Steps 1 to 7), because it tests the idea most likely to be wrong while it's cheap to fix: a route anyone may call without logging in, on the web app, where every other route needs the session cookie, and the promise that a private organization looks exactly like a missing one. Then the same for a person's profile (Steps 8 to 13), which needs a table of its own so that the original author's `User` stays as it is (Decision 4). Then the seed data, the documentation and the human checks.

## Context

Until now, nothing about an account or an organization could be read without logging in: a private organization looked as if it didn't exist (ORG.D1.US.J2.A1), and a profile was only ever its owner's. Many applications built on this template need the opposite for a few things: a team or company page, a creator's profile, a link someone shares so that others can see who they are before signing up.

This plan adds **public profiles, opt-in and off by default**: an organization's Owner or Admin, or a person for themselves, chooses `public`, and anyone on the internet can then read a small, fixed set of fields. Everything else stays private, and a private profile answers exactly as a missing one does.

It builds on what plans 9, 10 and 12 made: organizations and their roles, the user's description, and the `images` field of users and organizations, whose pictures are already public files opened by their link.

## User stories

The stories and where each one stands are in `docs/plans/user-stories/18-public-profiles-user-stories.md` (feature code `PUB`). That file is the source; this plan never copies it. In short:

- **D1** (PUB.D1.OM.J1.A1, A2; PUB.D1.VI.J1.A1): an Owner or Admin makes their organization public, or private again; a visitor opens a public organization's profile.
- **D2** (PUB.D2.US.J1.A1, A2; PUB.D2.VI.J1.A1): a person makes their profile public, or private again; a visitor opens it by username.
- **D3** (PUB.D3.AT.J1.A1 to A4): the threat model and the abuse cases: telling private from missing, reading more than was chosen, changing an organization one doesn't run, and cross-site requests.

The stories bring in one new actor, the **visitor** (VI): anyone with no account, or not logged in. The human maintainer asked for exactly this ("public resources where a user doesn't have to be signed in to see them", 2026-12-31), so it is raised here and in the hand-over rather than before the stories were written (Clause 6.5).

---

## Decisions taken on autopilot

Every decision here was taken by the AI agent, on 2026-12-31, without asking (the human maintainer's instruction above). Each says what it rests on and what it passed over, so the human maintainer can reverse it in a refactor. The score is the agent's, out of 10, for how well the choice serves in the long term (Clause 6.6(d)).

1. **The public routes live on the web app, under `/api/v1/public-profiles/`, not on the public API (`/public`).** The public API is for integrators with an API key; a visitor has no key, and the web app is the one a browser talks to. Passed over: `/public/v1/...` with no key (it would make `/public` mean two things: "with a key" and "with nothing"). The name is close to "public API"; the folder for these routes is `inbound/http/public_profiles/`, beside `private_api/` and `public_api/`, which a newcomer may misread. A rename (for example to `anonymous/`) is cheap later. 7/10.
2. **An organization's profile is found by its id; a person's by their username.** An organization has no readable name that is unique (two can share a name), and adding one, a slug, would need a new value object, uniqueness rules and a migration of its own: left out (the "Deliberately out of scope" list). A username is already unique, readable and what a person shares. 7/10.
3. **Visibility is a two-value choice, `private` or `public`, a `StrEnum` named `Visibility`, not a true/false flag.** It reads well in JSON (`"visibility": "public"`) and leaves room for a third value, such as "signed-in users only", without a breaking change, as GitLab's project visibility does. It lives in base's core (`value_objects/visibility.py`) because both base and Organizations use it. Passed over: `is_public: bool` (simpler, but a third value would break every client). 8/10.
4. **An organization's visibility is a column of `organizations`; a person's is a row in a new table, `user_profile_visibilities`.** Organizations is the Parties' own code, so its entity simply gains a field. `User` is the original author's: changing it needs a named exception only the human maintainer grants (Clause 10.2), so a person's choice is stored beside the user, in a table pointed at the user's id, and `User` doesn't change (the removal test of Clause 10.1(c) holds: drop the table and the code, and the users are as they were). An account with no row is private. The two differ in shape for that reason only; making them the same is a refactor question for the human maintainer: either the organization's moves to a table too, or `User` gains a field under an exception. 6/10.
5. **Changing visibility has a route of its own, `PUT …/visibility/`, not a field on the existing `PATCH` routes.** Making something public is a deliberate act with consequences outside the app, so it gets its own request, its own use case and its own test, and the existing update use cases (plans 9 and 10) don't change. `PUT` because the request sets the whole value and repeating it changes nothing. Passed over: a `visibility` field on `PATCH /organizations/{id}/` and `PATCH /account/profile/` (fewer routes, but it would change two working use cases). 7/10.
6. **An organization's Owner or Admin may change its visibility; a Member may not (403), a non-member gets 404.** It is the same rule as editing the name, the description and the images, which are exactly what becomes public (UpdateOrganization, plan 9). Passed over: Owner only (safer, but an Admin can already change everything the profile shows). 7/10.
7. **What a public profile shows, and nothing more.** An organization: `id`, `name`, `description`, `images`. A person: `username`, `description`, `images`. Never members, roles, documents, dates, the creator, an email address, a phone number or a person's id (plan 17's privacy duties, SEC.D5). The tests compare the whole set of field names, so adding one is a deliberate change. A person's id is left out because the username is the address, and the id adds nothing a visitor needs. 8/10.
8. **Private, missing and (for a person) deactivated all answer the same 404, with one error class, `PublicProfileNotFoundError` ("Profile not found."), in base's core.** One class for both profiles keeps the two answers identical. It sits in `core/common`, which both base's queries and Organizations' may import. Passed over: reusing `OrganizationNotFoundError` and `UserNotFoundError` (the second lives in base's `core/commands`, which queries may not import, and two messages would differ). 8/10.
9. **No new rate limit.** Every request already counts against its caller's per-IP request limits (SEC.D1.AT.J2.A1), these included, and every answer already carries `Cache-Control: no-store` (plan 17). Passed over: a separate, tighter limit on the public routes (more settings to explain, for a threat the existing limit already slows; PUB.D3.T6 is accepted in the stories). 7/10.
10. **No domain event when visibility changes.** Nothing listens: search doesn't hold visibility (a member's search is unchanged), and no email is sent. An event can be added the day something needs it (Clause 7.1). 8/10.
11. **The own-profile answer and the organization answers don't show visibility yet.** The `PUT` answer shows the value just set, and the public route shows the effect (200 or 404). Adding a `visibility` field to `GetOwnProfile` and to the organization lists would change five answers and their tests (plans 8, 9, 10 and 12); left out of the skateboard ("Deliberately out of scope"), and the first thing a frontend would ask for. 5/10.
12. **The new reads have their own small ports, `PublicOrganizationProfileReader` and `PublicUserProfileReader`, each with one method.** Adding a method to the existing `OrganizationReader` would break its fake in the unit tests, and base's `UserReader` is the original author's. Organizations' adapter is a method on the existing `SqlaOrganizationReader`, which already serves a second port (`MembershipExportReader`, plan 17) and so reuses its `images_for` (changed while building Step 5, from a new class first planned). Base's, `SqlaPublicUserProfileReader`, returns the `User` itself, whose mapping loads its images, as `GetOwnProfile` answers from the `User`. 7/10.
13. **A person's choice is written by a small repository port, `UserProfileVisibilityRepository`, with one method, `set_visibility`, whose SQLAlchemy adapter uses Postgres's `INSERT … ON CONFLICT DO UPDATE` on the new table**, as the Postgres rate-limit store counts. No `get`: nothing in the app needs it (the public read joins the table). The table is mapped to a plain outbound record, `UserProfileVisibilityRow`, like `RateLimitBucket`, only so that `map_tables`, and with it Alembic, registers it (changed while building Step 8, from "no mapping" first planned). Passed over: a core entity (no rules to keep). 7/10.
14. **A deleted account's choice goes by the database's `ON DELETE CASCADE`; a deleted organization's goes with its row.** No code is needed, and an integration test proves the first. 9/10.
15. **The stories and the plan were not committed on their own before the first failing test (Clause 13.3(a)).** Only the human maintainer runs `git`, and they were away. So a copy of both, as written before any code, is kept in `logs/plan18-design-snapshot/` (git-ignored), and the human maintainer can compare the final files with it. The human maintainer may still make the design commit first: the stories file and this plan are the only files under `docs/plans/` the build changes besides their status lines. 5/10.
16. **`make migration` was run by the agent**, an exception to Clause 4.8's note granted by the human maintainer for plan 18 (2026-12-31): "feel free to run whatever migration commands as well, okay? Run them yourself without me. I'm giving you extraordinary permissions, as I said." `git` and `gh` stay with the human maintainer: nothing in the work needs them before the commit.

### Not researched (Clause 6.11(b))

This design was drafted from the codebase's own patterns and general knowledge, not from studied reference works: it reuses the roles, the 404-for-outsiders rule, the CSRF contract, the per-IP limits and the image links that plans 9, 12 and 17 researched. GitLab's visibility levels (https://docs.gitlab.com/user/public_access/) are cited only as an example of a visibility choice with more than two values (Decision 3); its documentation was not studied for this plan. If the human maintainer wants this feature researched, the work to do is to read OWASP's Authorization Cheat Sheet (https://cheatsheetseries.owasp.org/cheatsheets/Authorization_Cheat_Sheet.html) for "deny by default" and compare it with Decisions 4, 7 and 8.

---

## Design

### Who may do what

- **An organization's visibility:** its Owner or an Admin changes it; a Member gets 403; anyone else 404 (ORG.D1.US.J2.A1).
- **A person's visibility:** only that person, for themselves; the route takes no username or id.
- **A public profile:** anyone, with or without an account; no cookie, API key or CSRF token.

### Routes

- `PUT /api/v1/organizations/{organization_id}/visibility/`, body `{"visibility": "public"}` or `{"visibility": "private"}`, session cookie and CSRF token: 200 `{"id": "…", "visibility": "public"}`; 401, 403, 404, 422.
- `GET /api/v1/public-profiles/organizations/{organization_id}/`, nothing needed: 200 `{"id", "name", "description", "images"}`; 404 `{"code": "HTTP_404_NOT_FOUND", "message": "Profile not found."}` when private or missing; 422 when the id isn't a UUID.
- `PUT /api/v1/account/profile/visibility/`, body as above, session cookie and CSRF token: 200 `{"visibility": "public"}`; 401, 422.
- `GET /api/v1/public-profiles/users/{username}/`, nothing needed: 200 `{"username", "description", "images"}`; 404 `{"code": "HTTP_404_NOT_FOUND", "message": "Profile not found."}` when private, deactivated or missing.

The images are shown as everywhere else since plan 12: each with its `id`, `url`, `filename`, `content_type`, `size_bytes`, `sha256`, `width`, `height`, `position` and `created_at`, never its storage key.

### Where the code goes

- **base's core:** `value_objects/visibility.py` (Decision 3), `public_profile_exceptions.py` (Decision 8), `commands/change_my_profile_visibility.py` and its port `commands/ports/user_profile_visibility_repository.py`, `queries/get_public_user_profile.py` and its port `queries/ports/public_user_profile_reader.py`.
- **base's outbound:** the table in `persistence_sqla/mappings/user_profile_visibility.py`, and `adapters/sqla_user_profile_visibility_repository.py`, `adapters/sqla_public_user_profile_reader.py`.
- **base's inbound:** `http/account/profile_visibility.py` (added to the account router) and `http/public_profiles/` (a router of its own, with no cookie, added to `make_v1_router`).
- **Organizations:** `Organization.visibility`, its column, `core/commands/change_organization_visibility.py`, `core/queries/get_public_organization_profile.py` and its port, `outbound/adapters/sqla_public_organization_profile_reader.py`, `inbound/http/private_api/change_organization_visibility.py`, and `inbound/http/public_profiles/` (returned by `make_web_routers` as a second router, with no cookie).
- **Wiring:** the new use cases and adapters are appended to `CoreProvider` (base) and `OrganizationsWebProvider` (Clause 10.1(e)); the public API gets nothing.

### Deliberately out of scope

- A paged directory of public organizations (the suggestion's third part), or of people.
- A readable address for an organization (a slug, Decision 2).
- Showing `visibility` in the own-profile answer and the organization answers (Decision 11).
- A third visibility value, such as "signed-in users only" (Decision 3 leaves room for it).
- Public profiles on the public API (`/public`) and the CLI.
- Hiding an image's link once a profile goes private (PUB.D3.T7, accepted).

---

## Proposed Changes

Each step is one or more TDD cycles: the tests first (RED, seen failing for the expected reason), then the least code that passes them (GREEN), then `make check`; a step that changes what a running entrypoint does also runs its own integration files with `make test-docker-file path=<path>` (Clause 8.6's note). The commands and counts are recorded under each step as it's built.

### The skateboard: an organization's public profile (D1, D3)

**Step 1. `Visibility`, and an organization that starts private (PUB.D1.OM.J1.A1).**
- Tests first: `tests/modules/organizations/unit/core/common/entities/test_organization.py` gains "a new organization is private"; `tests/base/unit/core/common/value_objects/test_visibility.py` pins the two values and their JSON spelling.
- Then: `src/app/base/core/common/value_objects/visibility.py`; `Organization.__init__` gains `visibility: Visibility = Visibility.PRIVATE`.

**Step 2. `ChangeOrganizationVisibility` (PUB.D1.OM.J1.A1, A2; PUB.D3.AT.J1.A3).**
- Tests first: `tests/modules/organizations/unit/core/commands/test_change_organization_visibility.py`: an Admin or Owner sets public and private, and the answer is the id and the new value; a Member's 403 and a non-member's 404 (from `CurrentOrganizationService`) leave it unchanged and commit nothing; the same value again is accepted.
- Then: `src/app/modules/organizations/core/commands/change_organization_visibility.py`.

**Step 3. The column, its migration, and the repository (PUB.D1.OM.J1.A1).**
- Tests first: `tests/modules/organizations/integration/with_infra/test_sqla_organization_repository.py` gains "visibility is stored and read back", and "an organization saved without one is private".
- Then: `visibility` column on `organizations` (`String`, not null, `server_default='private'`, so existing rows become private), mapped to `Organization.visibility`; `make migration msg="add organization visibility"`.

**Step 4. The route that changes it (PUB.D1.OM.J1.A1, A2; PUB.D3.AT.J1.A3, A4).**
- Tests first: `tests/modules/organizations/integration/with_infra/test_change_organization_visibility.py`: 200 for an Admin and an Owner, and the value is in Postgres; 403 for a Member and 404 for an outsider, unchanged; 422 for another value; 403 without the CSRF token; 401 logged out.
- Then: `inbound/http/private_api/change_organization_visibility.py`, added to the organizations router; `ChangeOrganizationVisibility` bound in `OrganizationsWebProvider`; the OpenAPI and container-binding snapshots updated.

**Step 5. Reading a public organization (PUB.D1.VI.J1.A1; PUB.D3.AT.J1.A1).**
- Tests first: `tests/modules/organizations/integration/with_infra/test_sqla_public_organization_profile_reader.py`: a public organization is found with its images in order; a private one, and an id nobody has, give `None`.
- Then: the port `core/queries/ports/public_organization_profile_reader.py` and `outbound/adapters/sqla_public_organization_profile_reader.py`.

**Step 6. `GetPublicOrganizationProfile` (PUB.D1.VI.J1.A1; PUB.D3.AT.J1.A1, A2).**
- Tests first: `tests/modules/organizations/unit/core/queries/test_get_public_organization_profile.py`: found gives exactly the four fields, each image with its link from `FileLinks`; not found raises `PublicProfileNotFoundError`.
- Then: `src/app/base/core/common/public_profile_exceptions.py`; `core/queries/get_public_organization_profile.py`.

**Step 7. The route anyone may call (PUB.D1.VI.J1.A1, PUB.D1.OM.J1.A2; PUB.D3.AT.J1.A1, A2).**
- Tests first: `tests/modules/organizations/integration/with_infra/test_public_organization_profile.py`: 200 with no cookie and exactly the four fields, the logo first; a logged-in member gets the same answer; private and missing give the same 404, byte for byte; 422 for an id that isn't a UUID; and the journey: an Admin makes it public, a visitor reads it, the Admin makes it private, the visitor gets 404.
- Then: `inbound/http/public_profiles/` (router and route) in Organizations, returned by `make_web_routers`; the query and the reader bound in `OrganizationsWebProvider`; the snapshots updated.

### A person's public profile (D2, D3)

**Step 8. The table and its repository (PUB.D2.US.J1.A1, A2).**
- Tests first: `tests/base/integration/with_infra/test_sqla_user_profile_visibility_repository.py`: an account with no row is private; `set` public then private reads back each; deleting the account deletes its row.
- Then: the port `core/commands/ports/user_profile_visibility_repository.py`, the table in `persistence_sqla/mappings/user_profile_visibility.py` (registered with the other tables), `adapters/sqla_user_profile_visibility_repository.py`; `make migration msg="add user profile visibilities"`.

**Step 9. `ChangeMyProfileVisibility` (PUB.D2.US.J1.A1, A2).**
- Tests first: `tests/base/unit/core/commands/test_change_my_profile_visibility.py`: sets the caller's own value, commits, and answers it; the same value again is accepted.
- Then: `src/app/base/core/commands/change_my_profile_visibility.py`.

**Step 10. The route that changes it (PUB.D2.US.J1.A1, A2; PUB.D3.AT.J1.A4).**
- Tests first: `tests/base/integration/with_infra/account/test_profile_visibility.py`: 200 and stored; 401 logged out; 422 another value; 403 without the CSRF token.
- Then: `inbound/http/account/profile_visibility.py`, added to the account router; the use case and the repository bound in `CoreProvider`; the snapshots updated.

**Step 11. Reading a public person (PUB.D2.VI.J1.A1; PUB.D3.AT.J1.A1).**
- Tests first: `tests/base/integration/with_infra/test_sqla_public_user_profile_reader.py`: a public, active account is found with its picture; a private one, a deactivated public one and a username nobody has give `None`.
- Then: the port `core/queries/ports/public_user_profile_reader.py` and `adapters/sqla_public_user_profile_reader.py`.

**Step 12. `GetPublicUserProfile` (PUB.D2.VI.J1.A1; PUB.D3.AT.J1.A1, A2).**
- Tests first: `tests/base/unit/core/queries/test_get_public_user_profile.py`: exactly the three fields, the picture with its link; not found raises `PublicProfileNotFoundError`; a username that isn't valid is not found too, never a 400, so it says nothing.
- Then: `src/app/base/core/queries/get_public_user_profile.py`.

**Step 13. The route anyone may call (PUB.D2.VI.J1.A1, PUB.D2.US.J1.A2; PUB.D3.AT.J1.A1, A2).**
- Tests first: `tests/base/integration/with_infra/test_public_user_profile.py`: 200 with no cookie and exactly the three fields; private, deactivated and missing give the same 404, byte for byte, and the same as an organization's; the journey: make it public, a visitor reads it, make it private, 404.
- Then: `inbound/http/public_profiles/` in base, added to `make_v1_router`; bound in `CoreProvider`; the snapshots updated.

### Seed data, documentation and checks

**Step 14. Seed data (PUB.D1.OM.J1.A1, PUB.D2.US.J1.A1).** The Avengers are public; tony-stark is public. Seed data has no tests of its own (Clause 8.4).

**Step 15. Documentation.** `CHANGELOG.md` 0.24.0; the roadmap and the README's checklist (Clause 12.9); the stories file's status columns from a full `make test-docker`.

**Step 16. Full verification and the simulated human checks.** `make check`, the full `make test-docker`, the spelling check (Clause 8.6(d)), then the human checks below run by the agent as written (Clause 9.10), recorded in `logs/`.

### Record of the build (2026-12-31, on autopilot)

Each RED was seen failing for the expected reason before its GREEN was written; every log is in `logs/` (git-ignored).

- **Step 1.** RED `uv run pytest tests/base/unit/core/common/value_objects/test_visibility.py tests/modules/organizations/unit/core/common/entities/test_organization.py -v`: `ModuleNotFoundError` for `visibility` (`logs/plan18-step1-red.log`). GREEN: 3 passed; `make check` 1560 passed.
- **Step 2.** RED `uv run pytest tests/modules/organizations/unit/core/commands/test_change_organization_visibility.py -v`: `ModuleNotFoundError`. GREEN: 8 passed; `make check` 1568 passed. One test was split in two: mypy narrowed the type after its first check and called the rest unreachable.
- **Step 3.** RED `make test-docker-file path=tests/modules/organizations/integration/with_infra/test_sqla_organization_repository.py`: 2 failed, `'Organization' object has no attribute 'visibility'` (unmapped). `make migration msg="add organization visibility"` (revision `4f260107af8d`, stairway 20 passed). GREEN: 17 passed; `make check` 1568 passed.
- **Step 4.** RED `make test-docker-file path=tests/modules/organizations/integration/with_infra/test_change_organization_visibility.py`: 8 failed with 404 "Not Found" (no route); 1 passed, the CSRF test, because the CSRF check refuses every write without its token before routing, so it covers a route before it exists (PUB.D3.AT.J1.A4 is that existing protection). GREEN: 9 passed; the OpenAPI snapshot refreshed with `uv run python -m tests.base.characterisation.main.test_openapi_snapshots` (one path added); `make check` 1568 passed.
- **Step 5.** RED `make test-docker-file path=tests/modules/organizations/integration/with_infra/test_sqla_organization_reader.py`: 3 failed, no `get_public_profile`. GREEN: 18 passed; `make check` 1568 passed. Built as a method on `SqlaOrganizationReader` rather than a new class (Decision 12, as changed).
- **Step 6.** RED `uv run pytest tests/modules/organizations/unit/core/queries/test_get_public_organization_profile.py -v`: `ModuleNotFoundError`. GREEN: 2 passed; `make check` 1570 passed. `organization_images.py`'s `_shown` became the public `shown_image`, to be reused.
- **Step 7.** RED `make test-docker-file path=tests/modules/organizations/integration/with_infra/test_public_organization_profile.py`: 5 failed, 404 "Not Found". GREEN: 5 passed, after the tests' visitor became a second client (clearing the first client's cookies also dropped the CSRF cookie its next login needed, 403). `tests/base/unit/main/test_modules.py` pins the module's routers and gained the new one; `make check` 1570 passed.
- **Step 9** (before Step 8's GREEN was run, since it needs no database). RED `uv run pytest tests/base/unit/core/commands/test_change_my_profile_visibility.py -v`: `ModuleNotFoundError`. GREEN: 2 passed.
- **Step 8.** RED: `ModuleNotFoundError` for the adapter (seen with `uv run pytest` on the host, a slip against Clause 8.6's note; it failed at import, before any database). The two tests pinning today's tables gained `user_profile_visibilities`; `make check` 1572 passed. `make migration msg="add user profile visibilities"` (revision `4b247e934ccd`, stairway 21 passed). GREEN `make test-docker-file path=tests/base/integration/with_infra/outbound/adapters/test_sqla_user_profile_visibility_repository.py`: 3 passed. A whole-folder run of Organizations' integration tests made between Steps 7 and 8 (`logs/plan18-stage1-organizations-folder.log`) errored on every test, because its image held Step 8's new table mapping before the migration existed: no result, superseded by the full run below.
- **Step 12** (before Step 11, since its port enters with its consumer's unit test, faked; Clause 8.3(a)). RED `uv run pytest tests/base/unit/core/queries/test_get_public_user_profile.py -v`: `ModuleNotFoundError`. GREEN: 6 passed; `own_profile.py`'s image list became the function `user_images_shown`, to be reused; `make check` 1578 passed.
- **Step 11.** RED `make test-docker-file path=tests/base/integration/with_infra/outbound/adapters/test_sqla_public_user_profile_reader.py`: `ModuleNotFoundError`. GREEN: 5 passed.
- **Step 10.** RED `make test-docker-file path=tests/base/integration/with_infra/account/test_profile_visibility.py`: 5 failed, 404 "Not Found"; the CSRF test passed already, as in Step 4. GREEN: 6 passed; snapshot refreshed; `make check` 1578 passed.
- **Step 13.** RED `make test-docker-file path=tests/base/integration/with_infra/test_public_user_profile.py`: 3 failed. GREEN: 3 passed; snapshot refreshed; `make check` 1578 passed. The container-bindings characterisation test gained the 7 new web bindings and 4 bindings the public API must not have: `make check` 1589 passed.
- **Step 14.** Seed data; `make check` 1589 passed.
- **Spelling** (Clause 8.6(d)): `typos --format brief --exclude '.secrets*' --exclude .env --exclude logs/ .`, no findings (`logs/plan18-typos-1.log`).
- **Step 16, full run.** `make test-docker > logs/plan18-make-test-docker.log 2>&1`: 2189 passed, 32 skipped, 0 failed (66 minutes), then the migrations: 21 passed. The stories file's counts are copied from its "User stories" table.
- **Step 16, simulated human checks** (Clause 9.10), against the development stack after `make down` and `make upd`, with `STORAGE_BACKEND=local`, `OPEN_DASHBOARDS=` and `SESSION_TTL_MIN=60` set in `.secrets` for the run and removed after. Each check's `shell` blocks were taken out of this plan by a script, unchanged, and run with `script --log-timing logs/plan18-sim-check<N>.timing -c "bash -v logs/plan18-sim-check<N>.sh" logs/plan18-sim-check<N>.log` (setup: `logs/plan18-sim-setup.log`); replay with `scriptreplay --divisor 4 --log-timing logs/plan18-sim-check1.timing logs/plan18-sim-check1.log`.
  - **Found:** every behaviour matched; the written Expect lines didn't, in four ways. The 404 body is `{"code":"HTTP_404_NOT_FOUND","message":"Profile not found."}`, not `{"error": …}` (five places); check 2.5's and check 4.4's 403 bodies were vague, now exact; checks 1.1 and 3.1 said "no id or dates", but each image carries its own `id` and `created_at`, so they now list the image's ten fields and say "outside the images". All fixed here; the File Summary also dropped a reader class Decision 12 folded into `SqlaOrganizationReader`.
  - **Re-run:** the blocks taken out again from the corrected plan were identical, and all four checks run again (`logs/plan18-sim-check<N>-rerun.log`) gave the same output.
  - **Relevance:** each check proves its stories and shows the running app, which the tests don't: check 1 the public read and the 404 likeness (PUB.D1.VI.J1.A1, PUB.D3.AT.J1.A1, A2), check 2 the change and the Member's refusal (PUB.D1.OM.J1.A1, A2, PUB.D3.AT.J1.A3), check 3 a person's profile and the picture opening from its link (PUB.D2.VI.J1.A1, PUB.D3.AT.J1.A1, A2), check 4 the change and the CSRF refusal (PUB.D2.US.J1.A1, A2, PUB.D3.AT.J1.A4). Nothing was removed.
  - **Not judged by the agent:** whether Tony's picture looks right, and whether the checks read clearly.
- **The human maintainer's run** (2026-12-31): checks 1 to 4, every result as expected, and Tony's picture looked right in the browser. Their review found a fault the simulation didn't: check 3.1 saved the answer to a file and check 3.2 pulled the picture's link out of it into a shell variable, so the request, its answer and the link were never on screen together. That was needless, since the seed fixes the link (Clauses 6.14 and 9.5). 3.1 now prints the profile directly, as check 1.1 does, and 3.2 writes the link out. The revised check 3 was run again by the agent (`logs/plan18-sim-check3-v2.log`): as expected.

---

## File Summary

- New in base: `core/common/value_objects/visibility.py`, `core/common/public_profile_exceptions.py`, `core/commands/change_my_profile_visibility.py`, `core/commands/ports/user_profile_visibility_repository.py`, `core/queries/get_public_user_profile.py`, `core/queries/ports/public_user_profile_reader.py`, `outbound/persistence_sqla/mappings/user_profile_visibility.py`, `outbound/adapters/sqla_user_profile_visibility_repository.py`, `outbound/adapters/sqla_public_user_profile_reader.py`, `inbound/http/account/profile_visibility.py`, `inbound/http/public_profiles/`, one migration.
- New in Organizations: `core/commands/change_organization_visibility.py`, `core/queries/get_public_organization_profile.py`, `core/queries/ports/public_organization_profile_reader.py`, `inbound/http/private_api/change_organization_visibility.py`, `inbound/http/public_profiles/`, one migration.
- Changed: `Organization` and its mapping (one field, one column); `SqlaOrganizationReader` (one method, Decision 12); `organization_images.py` and `own_profile.py` (a helper made reusable); the account and organizations routers, `make_v1_router` and `make_web_routers` (one line each); `CoreProvider` and `OrganizationsWebProvider` (appended bindings); the table registration; the seeds; the snapshot tests.

## Verification Plan

- **Automated:** each step's unit tests (`uv run pytest <path> -v`), `make check` after each GREEN, each step's integration files (`make test-docker-file path=<path>`), and the full `make test-docker` at the end.
- **Architecture:** `lint-imports` and `mypy`, both inside `make check`.
- **Spelling:** the `typos` hook over the repository (Clause 8.6(d)).
- **Simulated human checks** (Clause 9.10), then the human checks below.

---

## Human checks

The checks start here. Four journeys, run once, in order, against the seeded development stack. What the integration tests already prove (each refusal's status code on each route, the exact field names, the byte-for-byte 404s) is shown here only once each, where a story would otherwise have no human check. Every check was first run by the agent, as written (Clause 9.10; the record is under Step 16).

### Setup

1. In `.secrets`, set these four lines, each below every other line that sets the same name, since the last one wins (change any that are there; add those that aren't, at the end of the file):
   ```
   SEED_DB_WITH_TEST_DATA=true
   ```
   ```
   STORAGE_BACKEND=local
   ```
   ```
   OPEN_DASHBOARDS=
   ```
   ```
   SESSION_TTL_MIN=60
   ```
   - The seed fills the database with the superhero accounts and organizations, the Avengers and tony-stark already public; `local` keeps the seeded pictures on the server's disk, not in a cloud bucket; the empty `OPEN_DASHBOARDS` stops `make upd` opening the dashboards; `SESSION_TTL_MIN=60` lets a login go unused for 60 minutes instead of 5, since reading a step takes longer than a script does. Remove the last line after the checks.
2. Restart the stack, which empties the database, applies plan 18's two migrations and seeds it again:
   ```shell
   # SETUP 2: restart the stack: empty the database, migrate and seed
   make down
   make upd
   ```
   - If it stops with `dependency failed to start: container …-db_pg-1 is unhealthy`, run the same block again.
3. **Visitors and logins.** A visitor's request is a plain `curl` with no cookie file: nothing to log in, no token. A logged-in person's checks log in at their own start, in one block of three commands: a CSRF token for a fresh cookie file, the login, then a fresh token for the new session (`docs/plans/17-security.md`, D2). Changes send the token in `X-CSRF-Token`. Run each check's blocks in one terminal, from the project's folder: later blocks use shell variables earlier ones set.

### Seeded data the checks use

- **The Avengers** (`a0000000-0000-4000-8000-000000000001`): public; three pictures, the blue `avengers-logo.png` first. **natasha-romanoff** (password `BlackWidow!!Red1`) is its Admin; **peter-parker** (password `SpideySense2024!`) a Member.
- **The X-Men** (`a0000000-0000-4000-8000-000000000002`): private, like every organization but the Avengers.
- **tony-stark**: public, with the description "Genius, billionaire, philanthropist." and the picture `tony-at-the-lab.jpg`.
- **wade-wilson** (password `MaximumEffort2024!!!`): private, like every account but tony-stark's; no description, no picture.

### Who may do what

- **An organization's visibility:** its Owner or an Admin changes it; a Member gets 403; anyone else 404.
- **A person's visibility:** only that person, for themselves.
- **A public profile:** anyone, with no account.

### An organization's public profile (D1, D3)

1. **A visitor reads the Avengers' public profile: 200 with four fields and the logo first; the private X-Men and an id nobody has both get the same 404.**

   **Why:** a public organization shows a visitor what it is, with no account (PUB.D1.VI.J1.A1), and only its id, name, description and images, never its members or anything else (PUB.D3.AT.J1.A2). A private organization must look exactly like one that doesn't exist, or a visitor could learn which ids are real (PUB.D3.AT.J1.A1): so the X-Men's answer and a made-up id's are compared, side by side.

   **Acts on:** the Avengers (`a0000000-0000-4000-8000-000000000001`), the X-Men (`a0000000-0000-4000-8000-000000000002`), and an id nobody has (`a0000000-0000-4000-8000-000000000999`).

   As a visitor, with no cookie, read the Avengers' profile:
   ```shell
   # CHECK 1.1: a visitor reads the Avengers' public profile
   curl -sS http://localhost:8000/api/v1/public-profiles/organizations/a0000000-0000-4000-8000-000000000001/ \
     -w '%{stderr}%{http_code}\n' \
     | python3 -m json.tool
   ```
   - `-sS` hides the progress bar but shows errors; no `-b`, so no cookie is sent: this is anyone on the internet.
   - `-w '%{stderr}%{http_code}\n'` prints the status code on its own line; `| python3 -m json.tool` prints the JSON one field per line.

   Expect `200`, then exactly four fields: `"id": "a0000000-0000-4000-8000-000000000001"`, `"name": "Avengers"`, `"description": "Earth's mightiest heroes."`, and `"images"`, a list of three, in order: `avengers-logo.png` (`"position": 0`, the logo), `avengers-tower.png` (`1`) and `avengers-quinjet.png` (`2`). Each image shows the same ten fields as on the organization's own page: `"id"`, `"url"` (a `/files/public/…` link, no storage key), `"filename"`, `"content_type"`, `"size_bytes"`, `"sha256"`, `"width"`, `"height"`, `"position"` and the picture's own `"created_at"`. Outside the images: no members, roles, member count, documents, creator or dates.

   As the same visitor, ask for the private X-Men, then for an id nobody has:
   ```shell
   # CHECK 1.2: a visitor asks for the private X-Men, then for an id nobody has
   curl -sS http://localhost:8000/api/v1/public-profiles/organizations/a0000000-0000-4000-8000-000000000002/ \
     -w '\n%{http_code}\n'
   curl -sS http://localhost:8000/api/v1/public-profiles/organizations/a0000000-0000-4000-8000-000000000999/ \
     -w '\n%{http_code}\n'
   ```
   - The body is printed as it comes, then the status code below it (`-w '\n%{http_code}\n'`), so the two answers can be compared character for character.

   Expect the same two lines twice: `{"code":"HTTP_404_NOT_FOUND","message":"Profile not found."}`, then `404`. Nothing in either says whether an organization is there.

2. **The Avengers' Admin makes it private: the visitor gets 404 at once; a Member can't make it public (403); the Admin makes it public again: 200.**

   **Why:** an Owner or Admin chooses who sees the organization's profile (PUB.D1.OM.J1.A1), and making it private takes it down at once (PUB.D1.OM.J1.A2). A Member can't change it, because it's the same rule as editing what the profile shows (PUB.D3.AT.J1.A3; Decision 6): 403, not 404, since a Member may know the organization exists.

   **Acts on:** the Avengers (`a0000000-0000-4000-8000-000000000001`), as natasha-romanoff (its Admin), then peter-parker (a Member).

   **Prove** it starts public: the visitor's status code alone, since check 1.1 printed the whole answer:
   ```shell
   # CHECK 2.1: the Avengers' profile, before
   curl -sS http://localhost:8000/api/v1/public-profiles/organizations/a0000000-0000-4000-8000-000000000001/ \
     -o /dev/null \
     -w '%{http_code}\n'
   ```
   - `-o /dev/null` throws the body away, so only the status code shows.

   Expect `200`. Log in as `natasha-romanoff`:
   ```shell
   # CHECK 2.2: log in as natasha
   CSRF_TOKEN=$(curl -sS http://localhost:8000/api/v1/account/csrf-token/ \
     -c /tmp/natasha-romanoff.cookies \
     | jq -r .csrf_token)
   curl -sS -X POST http://localhost:8000/api/v1/account/login/ \
     -o /dev/null \
     -w '%{http_code}\n' \
     -b /tmp/natasha-romanoff.cookies \
     -c /tmp/natasha-romanoff.cookies \
     -H 'Content-Type: application/json' \
     -H "X-CSRF-Token: $CSRF_TOKEN" \
     -d '{"identifier": "natasha-romanoff", "password": "BlackWidow!!Red1"}'
   CSRF_TOKEN=$(curl -sS http://localhost:8000/api/v1/account/csrf-token/ \
     -b /tmp/natasha-romanoff.cookies \
     -c /tmp/natasha-romanoff.cookies \
     | jq -r .csrf_token)
   ```
   - The first command gets a CSRF token: `-c` starts a fresh cookie file; `| jq -r .csrf_token` takes the token out; `CSRF_TOKEN=$( … )` keeps it.
   - The second logs in: `-X POST` sends a POST; `-b` sends the cookie file and `-c` saves into it; `-H` adds a header; `-d` is the JSON body.
   - The third gets a fresh token for the new session. The first and third print nothing.

   Expect `200`. natasha makes the Avengers private, and the visitor asks again:
   ```shell
   # CHECK 2.3: natasha makes the Avengers private; the visitor asks again
   curl -sS -X PUT http://localhost:8000/api/v1/organizations/a0000000-0000-4000-8000-000000000001/visibility/ \
     -w '%{stderr}%{http_code}\n' \
     -b /tmp/natasha-romanoff.cookies \
     -c /tmp/natasha-romanoff.cookies \
     -H 'Content-Type: application/json' \
     -H "X-CSRF-Token: $CSRF_TOKEN" \
     -d '{"visibility": "private"}' \
     | python3 -m json.tool
   curl -sS http://localhost:8000/api/v1/public-profiles/organizations/a0000000-0000-4000-8000-000000000001/ \
     -w '\n%{http_code}\n'
   ```
   - `-X PUT` sets the whole value: `"private"` or `"public"`, nothing else.

   Expect `200` and `{"id": "a0000000-0000-4000-8000-000000000001", "visibility": "private"}`; then the visitor's `{"code":"HTTP_404_NOT_FOUND","message":"Profile not found."}` and `404`, the same as the X-Men's in check 1.2.

   Log in as `peter-parker`, a Member, in a cookie file of his own:
   ```shell
   # CHECK 2.4: log in as peter
   PETER_CSRF_TOKEN=$(curl -sS http://localhost:8000/api/v1/account/csrf-token/ \
     -c /tmp/peter-parker.cookies \
     | jq -r .csrf_token)
   curl -sS -X POST http://localhost:8000/api/v1/account/login/ \
     -o /dev/null \
     -w '%{http_code}\n' \
     -b /tmp/peter-parker.cookies \
     -c /tmp/peter-parker.cookies \
     -H 'Content-Type: application/json' \
     -H "X-CSRF-Token: $PETER_CSRF_TOKEN" \
     -d '{"identifier": "peter-parker", "password": "SpideySense2024!"}'
   PETER_CSRF_TOKEN=$(curl -sS http://localhost:8000/api/v1/account/csrf-token/ \
     -b /tmp/peter-parker.cookies \
     -c /tmp/peter-parker.cookies \
     | jq -r .csrf_token)
   ```
   Expect `200`. peter tries to make the Avengers public, and the visitor asks again:
   ```shell
   # CHECK 2.5: peter, a Member, tries to make the Avengers public; the visitor asks again
   curl -sS -X PUT http://localhost:8000/api/v1/organizations/a0000000-0000-4000-8000-000000000001/visibility/ \
     -w '%{stderr}%{http_code}\n' \
     -b /tmp/peter-parker.cookies \
     -c /tmp/peter-parker.cookies \
     -H 'Content-Type: application/json' \
     -H "X-CSRF-Token: $PETER_CSRF_TOKEN" \
     -d '{"visibility": "public"}' \
     | python3 -m json.tool
   curl -sS http://localhost:8000/api/v1/public-profiles/organizations/a0000000-0000-4000-8000-000000000001/ \
     -o /dev/null \
     -w '%{http_code}\n'
   ```
   Expect `403` and `{"code": "HTTP_403_FORBIDDEN", "message": "Not authorized."}`; then the visitor's `404`: still private.

   natasha makes it public again, and the visitor asks once more:
   ```shell
   # CHECK 2.6: natasha makes the Avengers public again; the visitor asks again
   curl -sS -X PUT http://localhost:8000/api/v1/organizations/a0000000-0000-4000-8000-000000000001/visibility/ \
     -w '%{stderr}%{http_code}\n' \
     -b /tmp/natasha-romanoff.cookies \
     -c /tmp/natasha-romanoff.cookies \
     -H 'Content-Type: application/json' \
     -H "X-CSRF-Token: $CSRF_TOKEN" \
     -d '{"visibility": "public"}' \
     | python3 -m json.tool
   curl -sS http://localhost:8000/api/v1/public-profiles/organizations/a0000000-0000-4000-8000-000000000001/ \
     -o /dev/null \
     -w '%{http_code}\n'
   ```
   Expect `200` and `{"id": "a0000000-0000-4000-8000-000000000001", "visibility": "public"}`; then the visitor's `200`.

### A person's public profile (D2, D3)

3. **A visitor reads tony-stark's public profile: 200 with three fields, and his picture opens from its link; the private peter-parker and a username nobody has both get the organization's 404.**

   **Why:** a person who made their profile public shows a visitor who they are (PUB.D2.VI.J1.A1), and only their username, description and picture, never their email address, phone number, role, id or dates (PUB.D3.AT.J1.A2). A private account looks exactly like a username nobody has, and like a private organization, so nothing tells them apart (PUB.D3.AT.J1.A1). Whether the picture looks right is only a person's to judge.

   **Acts on:** tony-stark, peter-parker, and a username nobody has (`nobody-at-all`).

   As a visitor, with no cookie, read tony's profile:
   ```shell
   # CHECK 3.1: a visitor reads tony-stark's public profile
   curl -sS http://localhost:8000/api/v1/public-profiles/users/tony-stark/ \
     -w '%{stderr}%{http_code}\n' \
     | python3 -m json.tool
   ```
   - The same form as check 1.1: `-w '%{stderr}%{http_code}\n'` prints the status code on its own line; `| python3 -m json.tool` prints the JSON one field per line.

   Expect `200`, then exactly three fields: `"username": "tony-stark"`, `"description": "Genius, billionaire, philanthropist."`, and `"images"`, a list of one: `tony-at-the-lab.jpg`, `"width": 1200`, `"height": 800`, with the same ten fields as in check 1.1, the picture's own `"id"` and `"created_at"` among them, and the `"url"` `/files/public/users/e0000000-0000-4000-8000-000000000012/images/kq3V8sXw0bTzRm1aPj2LfY9c.jpg`. Outside the image: no email address, phone number, role, user id or dates.

   Open the picture from that link, as a visitor's browser would. The seed fixes the link (`scripts/seed_db.py`), so it is written out here as 3.1 showed it, with the app's address in front, since on the disk it is a path on the app:
   ```shell
   # CHECK 3.2: open tony's picture from its link
   curl -sS http://localhost:8000/files/public/users/e0000000-0000-4000-8000-000000000012/images/kq3V8sXw0bTzRm1aPj2LfY9c.jpg \
     -o /dev/null \
     -w '%{http_code} %{content_type}\n'
   ```
   - `-o /dev/null` throws the picture's bytes away, since a terminal can't show them; `-w '%{http_code} %{content_type}\n'` prints the status code and the type the app sent.

   Expect `200 image/jpeg`. **Open the same link in a browser:**
   ```
   http://localhost:8000/files/public/users/e0000000-0000-4000-8000-000000000012/images/kq3V8sXw0bTzRm1aPj2LfY9c.jpg
   ```
   A 1200 by 800 picture labelled as Tony's seed picture.

   As the same visitor, ask for the private peter-parker, then for a username nobody has:
   ```shell
   # CHECK 3.3: a visitor asks for the private peter-parker, then for a username nobody has
   curl -sS http://localhost:8000/api/v1/public-profiles/users/peter-parker/ \
     -w '\n%{http_code}\n'
   curl -sS http://localhost:8000/api/v1/public-profiles/users/nobody-at-all/ \
     -w '\n%{http_code}\n'
   ```
   Expect the same two lines twice, the same as the private X-Men's in check 1.2: `{"code":"HTTP_404_NOT_FOUND","message":"Profile not found."}`, then `404`.

4. **wade-wilson makes his profile public: a visitor reads it; a request without the CSRF token can't change it (403); he makes it private again: 404.**

   **Why:** a person chooses who sees their profile (PUB.D2.US.J1.A1), and making it private takes it down at once (PUB.D2.US.J1.A2). Another web site can't make a logged-in person's browser change it: without the CSRF token it's refused, like every other change (PUB.D3.AT.J1.A4).

   **Acts on:** wade-wilson's profile (private at the start; no description, no picture).

   **Prove** it starts private:
   ```shell
   # CHECK 4.1: wade's profile, before
   curl -sS http://localhost:8000/api/v1/public-profiles/users/wade-wilson/ \
     -w '\n%{http_code}\n'
   ```
   Expect `{"code":"HTTP_404_NOT_FOUND","message":"Profile not found."}`, then `404`. Log in as `wade-wilson`:
   ```shell
   # CHECK 4.2: log in as wade
   CSRF_TOKEN=$(curl -sS http://localhost:8000/api/v1/account/csrf-token/ \
     -c /tmp/wade-wilson.cookies \
     | jq -r .csrf_token)
   curl -sS -X POST http://localhost:8000/api/v1/account/login/ \
     -o /dev/null \
     -w '%{http_code}\n' \
     -b /tmp/wade-wilson.cookies \
     -c /tmp/wade-wilson.cookies \
     -H 'Content-Type: application/json' \
     -H "X-CSRF-Token: $CSRF_TOKEN" \
     -d '{"identifier": "wade-wilson", "password": "MaximumEffort2024!!!"}'
   CSRF_TOKEN=$(curl -sS http://localhost:8000/api/v1/account/csrf-token/ \
     -b /tmp/wade-wilson.cookies \
     -c /tmp/wade-wilson.cookies \
     | jq -r .csrf_token)
   ```
   Expect `200`. wade makes his profile public, and the visitor reads it:
   ```shell
   # CHECK 4.3: wade makes his profile public; the visitor reads it
   curl -sS -X PUT http://localhost:8000/api/v1/account/profile/visibility/ \
     -w '%{stderr}%{http_code}\n' \
     -b /tmp/wade-wilson.cookies \
     -c /tmp/wade-wilson.cookies \
     -H 'Content-Type: application/json' \
     -H "X-CSRF-Token: $CSRF_TOKEN" \
     -d '{"visibility": "public"}' \
     | python3 -m json.tool
   curl -sS http://localhost:8000/api/v1/public-profiles/users/wade-wilson/ \
     -w '%{stderr}%{http_code}\n' \
     | python3 -m json.tool
   ```
   Expect `200` and `{"visibility": "public"}`; then the visitor's `200` and exactly `{"username": "wade-wilson", "description": null, "images": []}`.

   The same request to make it private, but without the CSRF token, as another site would send it from wade's browser:
   ```shell
   # CHECK 4.4: a request without the CSRF token tries to make it private; the visitor reads it
   curl -sS -X PUT http://localhost:8000/api/v1/account/profile/visibility/ \
     -w '%{stderr}%{http_code}\n' \
     -b /tmp/wade-wilson.cookies \
     -c /tmp/wade-wilson.cookies \
     -H 'Content-Type: application/json' \
     -d '{"visibility": "private"}' \
     | python3 -m json.tool
   curl -sS http://localhost:8000/api/v1/public-profiles/users/wade-wilson/ \
     -o /dev/null \
     -w '%{http_code}\n'
   ```
   - The same as 4.3's first request, with `"private"`, and without the `X-CSRF-Token` header: wade's cookie goes, as a browser sends it to any site's request, but the token, which another site can't read, doesn't.

   Expect `403` and `{"code": "HTTP_403_FORBIDDEN", "message": "Missing or invalid CSRF token."}`; then the visitor's `200`: unchanged.

   wade makes it private, with the token, and the visitor asks again:
   ```shell
   # CHECK 4.5: wade makes his profile private; the visitor asks again
   curl -sS -X PUT http://localhost:8000/api/v1/account/profile/visibility/ \
     -w '%{stderr}%{http_code}\n' \
     -b /tmp/wade-wilson.cookies \
     -c /tmp/wade-wilson.cookies \
     -H 'Content-Type: application/json' \
     -H "X-CSRF-Token: $CSRF_TOKEN" \
     -d '{"visibility": "private"}' \
     | python3 -m json.tool
   curl -sS http://localhost:8000/api/v1/public-profiles/users/wade-wilson/ \
     -w '\n%{http_code}\n'
   ```
   Expect `200` and `{"visibility": "private"}`; then the visitor's `{"code":"HTTP_404_NOT_FOUND","message":"Profile not found."}` and `404`.

Human checks end here.
