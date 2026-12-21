# 17. Security: abuse limits, browser and error hardening, account recovery, privacy (POPIA), scoped access, and safe operation

> **Status: built, and all 34 human checks passed, 2026-12-20; waiting to be committed. Step 0, Steps 1a to 1k (D1), Steps 2a to 2g (D2), Steps 3a to 3h (D3), D4's kept steps (4a, 4b, 4f, 4g, 4h) and D5's 5a to 5d and 5f to 5h are built (5e dropped by Decision 81), D6's kept step 6f is done, and the human maintainer has run D1's to D7's human checks (check 34 found the settings error that showed secrets, fixed by Decision 89); D7's 7a (blocking `pip-audit`) is deferred by Decision 83, 7c is settled with no new code by Decision 84, backups are left to the operator's cloud provider by Decision 85, and the rest of 7d is done (Decision 86: the deployment wiki page's proxy requirements and a test pinning the `127.0.0.1` port bindings; CI hardening deferred to the roadmap), so every step plan 17 kept is built, and D7's one human check (24) is written too; Decision 88 cut the human checks from 44 to 24, then added ten quick ones (25 to 34), so every story has one. Decision 69 trimmed what's left to what one developer can maintain. Nothing is committed since the stories and this plan (v0.20.4).** Written by the AI agent on autopilot, at the human maintainer's request, from the approved user stories and a day of research (OWASP first, then reference code downloaded into `ai_research/17-security/`). Decisions 1 to 22 were taken by the human maintainer on 2026-11-18 to 2026-11-23, and the rest as the code needed them, one at a time (`AGENTS.md` 4.10); ten stories are deferred to later plans (six on 2026-11-18, four by Decision 69). The stories and this plan were committed on their own, before the first RED (`AGENTS.md` 1.4), and later commits update this plan with whatever the code teaches us.
>
> **Order of work** (decided by the human maintainer, 2026-11-18): the domains in the stories file's order, D1 to D7, with "Running it safely" always last.
>
> **Ground rule: tried and tested industry conventions over newer methods** (set by the human maintainer, 2026-11-18). Every security choice in this plan prefers the method the industry has used longest and most widely (what the major frameworks ship by default, and what is easiest to research, test and troubleshoot) over a newer method, even one OWASP endorses. An option that is newer says so plainly, and is chosen only when the human maintainer asks for it. No time is spent exploring frontier options. The human maintainer's words: "I am not a security expert, I am a web developer, not a pen tester. If something goes wrong we should be able to troubleshoot based on knowledge that is easy to research and test. This is why we need to rely on tried and tested methods and industry conventions. New methodology is good but it assumes that I have experience in that specific security methodology."
>
> **Ground rule: don't overbuild; a solo developer maintains this** (set by the human maintainer, 2026-12-09). Every security feature is weighed against what it costs a solo developer to maintain: its code, its complexity, and the thinking it asks of whoever reads it later. When the AI agent isn't sure a feature earns that cost, it asks before building it, with an option to accept the risk, and the human maintainer prioritises or deprioritises it (as Decision 68 did). The human maintainer's words: "this is a repo designed to be maintained by a solo developer. We have to think about the cost of maintenance, complexity, cognitive cost when designing security features. Be conservative about features by asking me about them if you are unsure, and I will then prioritize or deprioritize a features. This should be in the security plan so we don't overbuild" (one word's spelling corrected for the spellchecker). And: "We cant worry about every vulnerability otherwise we will never launch". **The OWASP Top 10 is the yardstick for that weighing** (2026-12-09): each security feature or accepted risk brought to the human maintainer names the OWASP Top 10:2025 category it falls under (https://top10.owasp.org/2025), or says it falls under none, so a solo developer can put what the Top 10 ranks highest first and ship. The human maintainer's words: "I ask about OWASP because of the fact this this codebase is for solo developers and that OWASP top 10 gives us a way to prioritise instead of trying to fix every vulnerability. Otherwise we will never ship" (one word's spelling corrected for the spellchecker).

## Goal

The template is safe to deploy as it is: attackers can't guess their way into accounts or wear the server down, errors reveal nothing useful, users can recover and protect their accounts, personal information is handled as South Africa's Protection of Personal Information Act (POPIA) requires, every key and admin reaches only what it should, and an operator can run it safely.

The minimum baseline is the security setup of a private Node/Express app the human maintainer runs (security headers, HSTS, parameter-pollution guard, CORS allowlist, body size limits, input sanitising, trusted proxy, layered per-IP rate limits, server-side sessions, development-only verbose errors, a generic 404, a "too busy" 503, request logging). Its intent is kept, not its configuration (its CORS allowed every origin, its cookie was readable by scripts and lived 30 days).

## User stories and threat model

> **The stories and the threat model live in [`user-stories/17-security-user-stories.md`](user-stories/17-security-user-stories.md)** (feature code `SEC`): 7 domains, 52 stories, 14 of them protections that existed before this plan (11 fully built, 3 partly), and 14 deferred or moved and greyed out (6 by Decisions 12, 13 and 17, 4 by Decision 69, the privacy notice moved to plan 18 by Decision 81, blocking `pip-audit` by Decision 83, backups to the operator's cloud provider by Decision 85, and CI hardening by Decision 86). That file is the source; this plan never copies it.

Each domain there opens with the four questions of the OWASP Threat Modeling Cheat Sheet (https://cheatsheetseries.owasp.org/cheatsheets/Threat_Modeling_Cheat_Sheet.html). This plan answers the third one ("what are we going to do about it?") in code.

### Story changes the research proposes (applied on 2026-11-18)

The research found things the stories get wrong or miss. The human maintainer asked for all of them to go into the stories file (2026-11-18), and for the next conversation to be which stories to grey out and defer, so the work fits in two to four weeks. A criterion that depends on a decision still open says so in the stories file. Each change points to the research note that backs it. New story IDs, as written into the stories file: SEC.D1.AT.J2.A4 (limit per API key), SEC.D1.AT.J3.A1 (parameter pollution), SEC.D2.AT.J1.A6 (absolute session lifetime), SEC.D3.AT.J1.A5 (`/metrics` and docs pages), SEC.D3.AT.J2.A2 and A3 (log, header and command injection), SEC.D4.AT.J1.A2 (admin set-password), SEC.D4.US.J3.A1 (admin resets a second factor), SEC.D4.SY.J1.A1 (security notification emails), SEC.D7.OP.J3.A1 and A2 (hardened production stack, CI).

**D1 Abuse limits** (`ai_research/17-security/notes/d1-abuse-limits.md`)
1. **SEC.D1.T6 (parameter pollution) is closed:** FastAPI reads a single-value parameter with `.get` and Starlette's multidict keeps the last value (https://github.com/fastapi/fastapi/blob/78c4324f0c56bc5282a459978779a9e532d19709/fastapi/dependencies/utils.py#L749-L777, https://github.com/Kludex/starlette/blob/2269e9a08c1edd3dfdea865710f40f84c857b623/starlette/datastructures.py#L281). Mark it handled before plan 17, with one integration test as its story's proof.
2. **The IPv6 prefix becomes a setting, default `/64`,** and an IPv4-mapped IPv6 address is turned back into IPv4 first. No OWASP sheet or ASVS requirement names a prefix; django-ratelimit uses /64 and express-rate-limit /56 (https://github.com/express-rate-limit/express-rate-limit/blob/f2fbded251a5c2186c244b612dabee970f5ad3c1/source/ip-key-generator.ts#L24-L60).
3. **`Retry-After` on login and sign-up is a fixed, coarse value** (the whole window), never a countdown or a "you have N attempts left" (https://cheatsheetseries.owasp.org/cheatsheets/Authentication_Cheat_Sheet.html).
4. **Password reset is the escape hatch:** it always works and clears the username's login count, so an attacker can't keep an owner locked out (ASVS 6.1.1, https://github.com/OWASP/ASVS/blob/82fb2f41cdb623e0b11e4d9a6b97c4306c1d119c/5.0/en/0x15-V6-Authentication.md). The stories' "never locked for good" stays; OWASP's Authentication sheet, NIST and django-axes allow permanent lockout, and this plan records that it deliberately doesn't (Decision 3).
5. **The per-day request window is dropped** (Decision 4): on Postgres every window is one more write per request.
6. **New threats:** slow-request attacks (slowloris; only the reverse proxy can stop them, so it goes to D7's TLS story), and one API key flooding the API from many IP addresses (new story **SEC.D1.AT.J2.A4**, a limit per API key).
7. **What happens when the limit store is down:** login answers 503 (fails closed); the general request limit lets requests through (fails open).

**D2 Browser-facing** (`notes/d2-d3-browser-and-errors.md`)
1. **SEC.D2.AT.J1.A1:** production refuses to start with `COOKIE_SECURE=false`, and the cookie gets the `__Host-` prefix (ASVS 3.3.1; OWASP Session Management calls it "Recommended for session IDs"). Log-out must then delete the cookie with `Secure` too, or browsers ignore the deletion. HSTS is `max-age=63072000; includeSubDomains`, production only, never `preload` (https://cheatsheetseries.owasp.org/cheatsheets/HTTP_Strict_Transport_Security_Cheat_Sheet.html).
2. **New story SEC.D2.AT.J1.A6, an absolute session lifetime:** today a session can be refreshed forever (`src/app/base/outbound/auth_ctx/service.py:50-55`). OWASP Session Management says "should"; ASVS 7.3.2 requires it.
3. **SEC.D2.AT.J1.A2 names its defense:** CSRF tokens as a signed double-submit cookie (Decision 6), exempting `/public` (API keys travel in a header browsers never add). `SameSite=Lax` alone isn't enough here: FastAPI parses a body with no `Content-Type` as JSON (https://github.com/fastapi/fastapi/blob/78c4324f0c56bc5282a459978779a9e532d19709/fastapi/routing.py#L438-L485), and accepting or declining an invitation is a `POST` with no body.
4. **SEC.D2.AT.J1.A3's exemption list adds `/public/docs` and `/public/redoc`,** which are live in production today (`src/app/base/main/run_public_api.py`).
5. **SEC.D2.AT.J1.A4:** production also refuses to start with `COOKIE_HTTPONLY=false`.

**D3 What errors and inputs reveal** (`notes/d2-d3-browser-and-errors.md`)
1. **SEC.D3.AT.J1.A4 is only partly built.** Same status and message for an unknown username and a wrong password, yes; but an unknown username returns before any bcrypt work (`src/app/base/outbound/auth_ctx/handlers/log_in.py:73-74`), so response time reveals which usernames exist (OWASP's "quick exit" anti-pattern; ASVS 6.3.8). An inactive account with the right password also gets its own message (line 79-80). Developed becomes *Partly*.
2. **SEC.D3.T3 (CLI enumeration) is confirmed open:** `RawPassword(...)` runs only when the user exists (`src/app/base/main/cli/identity_provider.py:46`), so a rule-breaking password prints the rule for a real username and "Invalid username or password." for an unknown one.
3. **SEC.D3.AT.J1.A1:** delete the debug route (its own docstring says so; a development-only 500 route already exists in `src/app/base/inbound/http/health/router.py`), and production refuses to start with `DEBUG_MODE=true`.
4. **SEC.D3.AT.J1.A2:** the private app's 500 body is already opaque (`{"code":"HTTP_500_INTERNAL_SERVER_ERROR","message":"Internal server error"}`). The public sub-app's own handler answers in plain text first; one test pins the public 500 body.
5. **SEC.D3.T7 (log injection) is closed in practice:** the JSON log formatter escapes newlines, and every user value that reaches a log is a value object that forbids line breaks. One test pins it. **SEC.D3.T8 is closed:** no subprocess or shell calls, and no user value goes into a response header.
6. **SEC.D3.T5 widens:** sign-up and profile edit also reveal taken **email addresses and phone numbers** (409 naming the field), not only usernames. Decision 8.
7. **New threats:** `/metrics` and `/openapi.json` are open in every environment; the public `/docs` too.

**D4 Account recovery and trust** (`notes/d4-account-recovery.md`)
1. **SEC.D4.US.J1.A1 (reset)** adds: the link is built from a public-URL setting, never from the request's `Host`; the token travels in the URL fragment (`#token=`) so it never reaches a server log or a `Referer`; the token is made by the email handler, never stored in an event (an event's payload is kept in `event_outbox`; *overridden by Decision 70: the command makes it, and the event carries it*); the request answers in about the same time for a real and an unknown email (the email is sent after the response); a reset also asks for the second factor when one is on (ASVS 6.4.3); the user gets a "your password was changed" email.
2. **SEC.D4.US.J2.A1 (verify email)** adds: changing your email waits as a pending change until the new address confirms, and the old address gets a notice (today it changes at once, `src/app/base/inbound/http/account/update_own_profile.py:73-82`).
3. **SEC.D4.US.J2.A2:** the check is the Have I Been Pwned range API with padding (only 5 hex characters of a SHA-1 leave the server, https://haveibeenpwned.com/API/v3#PwnedPasswords), with a small bundled list as the fallback when the API is unreachable (Decision 7).
4. **SEC.D4.US.J2.A3 (second factor)** names TOTP first, with recovery codes; passkeys after plan 18. TOTP isn't phishing-resistant, so that is an accepted risk in D4's threat model until passkeys exist.
5. **New stories:** an admin resets a user's second factor (ASVS 6.4.4); security notification emails (password changed, email changed, second factor on or off); the CLI login asks for the second factor.
6. **New threats:** an admin setting a user's password doesn't end that user's sessions (`src/app/base/core/commands/set_user_password.py`), and changing a password doesn't revoke API keys. An attacker who signs up with someone else's email can make an API key that survives the owner's later password reset.

**D5 Privacy and POPIA** (`notes/d5-d6-d7-privacy-access-ops.md`)
1. **SEC.D5.T12 now cites the gazetted text:** Regulation 6.4 of the amended Regulations (GN 6126, GG 52523, 17 April 2025) says "opt-out shall not constitute consent" (https://www.gov.za/sites/default/files/gcis_document/202504/52523gon6126.pdf).
2. **New criterion from Regulation 3.6:** the user is told in writing, within 30 days, what was done about a correction or deletion request. A confirmation email covers it.
3. **SEC.D5.US.J1.A1 (export)** adds: the line telling the user they may ask for corrections (s23(2)); "other members of my organizations" as a category of who sees my information.
4. **SEC.D5.US.J1.A3 (delete) is blocked today:** `organizations.created_by_user_id` and `organization_memberships.invited_by_user_id` reference `users` with no `ondelete`, so deleting anyone who created an organization or invited someone fails. Both become `SET NULL`.
5. **SEC.D5.SY.J1.A2's promise is false today:** Loki has no compactor with `retention_enabled` (`observability/loki/loki-config.yml`), so logs are kept forever; Grafana uses admin/admin; and the default console email sender logs every email body, which would put password-reset links in the logs. *Corrected on 2026-11-18: Loki and Grafana run only in development (their Compose profile is off in production), so the production problem is different: production logs are the app's and worker's own output, which Docker stores with no rotation by default, so they grow for ever. Decision 18 answers it.*
6. **SEC.D5.T6 is open:** `phone_number` is required and unique. Decision 9.
7. **SEC.D5.T11 (children) is accepted as the operator's duty:** neither the Act nor the Regulator prescribes age checks.
8. **One sentence on words:** POPIA's "operator" is a processor such as the email provider; this file's Operator actor is POPIA's *responsible party*.

**D6 Who may do what** (`notes/d5-d6-d7-privacy-access-ops.md`)
1. **SEC.D6.OP.J1.A1 (admin record)** adds four actions: admin creates a user, admin edits a profile, an organization is deleted, a member is removed. "Can't be changed through the app" is enforced by a trigger; the database owner can still change it until the app runs as a non-owner role (that role split belongs with the parked row-level-security work, plan 14).

**D7 Running it safely** (`notes/d5-d6-d7-privacy-access-ops.md`)
1. **SEC.D7.OP.J1.A1:** CI never runs `pip-audit` at all, and the hook's `|| echo` also hides network failures. The 29 open findings are fixed before blocking is turned on.
2. **SEC.D7.OP.J1.A3 widens:** the `env.example` placeholders for `JWT_SECRET` and `PASSWORD_PEPPER` pass the length check, so a deployment that never replaces them starts with public secrets. Production refuses known placeholders. (`docs/wiki/content/docker-deployment/production-deployment.md:71` says it already fails; it doesn't.)
3. **SEC.D7.OP.J2.A1:** the API refuses plain HTTP rather than redirecting it (OWASP Transport Layer Security Cheat Sheet: API endpoints shouldn't redirect, so clients that sent credentials over HTTP fail loudly).
4. **New threats, each a story:** production starts uvicorn with `--reload` (`docker-entrypoint.sh:12`); the app connects to Postgres as the superuser; promtail mounts the Docker socket; Grafana, Flower and Redis have default or no credentials; images aren't pinned by digest; CI actions are pinned by tag with no `permissions:` block.

## How this plan was researched

Everything is in `ai_research/17-security/` (git-ignored): `repos/` (cloned, read only, never run), `web/` and `text/` (downloaded pages and plain-text copies), and `notes/` (one file per area, every claim with a pinned link). Re-read the notes, not this summary, when a step starts.

**Primary sources**
- OWASP Cheat Sheet Series, at commit `c12dd22`: https://github.com/OWASP/CheatSheetSeries/tree/c12dd22e17cefa0b8448f3a82b15a60bb3357914/cheatsheets (published at https://cheatsheetseries.owasp.org/)
- OWASP ASVS 5.0, at commit `82fb2f4`: https://github.com/OWASP/ASVS/tree/82fb2f41cdb623e0b11e4d9a6b97c4306c1d119c/5.0/en
- OWASP Top 10 2025: https://top10.owasp.org/2025/
- NIST SP 800-63B (revision 4): https://pages.nist.gov/800-63-4/sp800-63b.html
- POPIA (Act 4 of 2013), as published by the Information Regulator: https://inforegulator.org.za/wp-content/uploads/2025/08/PROTECTION-OF-PERSONAL-INFORMATION-ACT-4-OF-2013.pdf
- Amended POPIA Regulations, 17 April 2025: https://www.gov.za/sites/default/files/gcis_document/202504/52523gon6126.pdf
- Information Regulator, fact sheet on security compromises: https://inforegulator.org.za/2025/08/19/fact-sheet-handling-of-security-compromises/

**Reference repositories** (each pinned to the commit that was read)
- limits (rate-limit strategies and storage): https://github.com/alisaifee/limits/tree/0492c4fbef45c0f66c88c5feb00cb1270af238fa
- slowapi (FastAPI rate limiting; read for what to avoid): https://github.com/laurentS/slowapi/tree/d3442b2e1425a9db535732a0a06248470c7f9fd5
- django-ratelimit: https://github.com/jsocol/django-ratelimit/tree/e1130454337f4fd77c0cee98ff9e2d842388f85b
- django-axes (login lockout): https://github.com/django-commons/django-axes/tree/ba9926171dd93e1006c23bb54cb6bfc274b21fd6
- express-rate-limit (IPv6 handling): https://github.com/express-rate-limit/express-rate-limit/tree/f2fbded251a5c2186c244b612dabee970f5ad3c1
- uvicorn (proxy headers, concurrency limit): https://github.com/Kludex/uvicorn/tree/3eb9a9ab9af69005c687728097461c1fd2a95db9
- Starlette 1.7.0, the version this project pins (body size limit, CORS): https://github.com/Kludex/starlette/tree/2269e9a08c1edd3dfdea865710f40f84c857b623
- FastAPI 0.142.2, the version this project pins: https://github.com/fastapi/fastapi/tree/78c4324f0c56bc5282a459978779a9e532d19709
- Django (security middleware, CSRF, reset tokens, password validators): https://github.com/django/django/tree/9e2e5a31e2ef2e8673d3c2a38d2a391dbf42cf23
- Go's `net/http` cross-origin protection (the Fetch Metadata algorithm): https://github.com/golang/go/blob/1b321e59ce016f65765df3efb4d769ecef148ad7/src/net/http/csrf.go#L132-L175
- asgi-csrf: https://github.com/simonw/asgi-csrf/tree/e23af3215539317707c60266e1b5122a77f026ca
- secure (Python headers package; read and not chosen): https://github.com/TypeError/secure/tree/5878d0d6c2f00945ef5b81a82746eba57bd44cfc
- fastapi-users (reset and verify flows): https://github.com/fastapi-users/fastapi-users/tree/e9c57ff7ff2fd385bb0f6f795b524e9736b64290
- pwned-passwords-django: https://github.com/ubernostrum/pwned-passwords-django/tree/05c4eeff27500e34e3819c2e48eff6eb10495f4e
- pyotp (TOTP): https://github.com/pyauth/pyotp/tree/98c44b5b3294d7a24fe883622ad9d1e76c0687a1
- django-otp (TOTP devices, recovery codes): https://github.com/django-otp/django-otp/tree/1c77c58f6785b49da3250b01dedbbc77ed0429ae
- django-auditlog (audit records): https://github.com/django-commons/django-auditlog/tree/6a2a88f90f908b7d2aa9aa9e62a077a4c330cb18
- django-oauth-toolkit (token scopes): https://github.com/django-oauth/django-oauth-toolkit/tree/285ba9c38306bccf798cc4f9fe64fbbae8659e40
- pip-audit 2.10.1, the version this project pins: https://github.com/pypa/pip-audit/tree/9bd0eff568298f4fbdecfd4477d9463dba8e6393

## Design

Each part starts with the use case it serves (`AGENTS.md` 4.10). Paths for new files are proposals; each is settled at its step's RED.

### Shared groundwork (used by several domains)

**Use case:** several protections need the same three things (the client's real IP address, "refuse to start in production when a setting is unsafe", and one place to declare new settings), so they are built once, first.

- **The client's IP address** (D1, D5, D6). One setting, `APP_TRUSTED_PROXIES` (empty by default). The app factory wraps the app in uvicorn's `ProxyHeadersMiddleware` with that list, and uvicorn starts with `--no-proxy-headers`, so only the app decides. uvicorn walks `X-Forwarded-For` right to left and takes the first address that isn't a trusted proxy (https://github.com/Kludex/uvicorn/blob/3eb9a9ab9af69005c687728097461c1fd2a95db9/uvicorn/middleware/proxy_headers.py#L28-L63); with `*` it would take the leftmost, which the attacker writes. This is the only setup the ASGI integration tests can prove. ASVS 15.3.4.
- **A production safety check at startup** (D2, D3, D7). One function, run by every entrypoint's settings loading, that refuses to start when `ENVIRONMENT=production` and any of these hold: `COOKIE_SECURE=false`, `COOKIE_HTTPONLY=false`, `APP_DEBUG_MODE=true`, `JWT_SECRET` or `PASSWORD_PEPPER` equal to the `env.example` placeholder, the console email sender selected. It follows the existing pattern: the app already refuses a short `JWT_SECRET`. Django only warns (https://github.com/django/django/blob/9e2e5a31e2ef2e8673d3c2a38d2a391dbf42cf23/django/core/checks/security/base.py#L95-L98), which is easy to miss; Decision 2.
- **Every new setting** gets its loader test (`AGENTS.md` 2.3) and an entry in `env.example`.

### D1 Abuse limits

**Use case:** an attacker can't guess passwords, mass-create accounts or flood the server, while the real owner is never locked out for good (SEC.D1.*).

- **One store port, one service, two stores.** A `RateLimitStore` port in `src/app/base/core/common/ports/` that only stores counts, and a `RateLimiter` service in `src/app/base/core/common/services/` that works out the windows and decides (Decision 24), reading the time through a `UtcClock` port (Decision 25) and hashing every key before a store sees it (Decision 26). The Postgres store (the default) and the Redis store (optional) live in `src/app/base/outbound/adapters/` (Decision 28). A setting `RATE_LIMIT_STORE=postgres|redis` in `.env` chooses; Redis uses the existing `REDIS_*` settings. **The Redis adapter is a priority, never deferred** (the human maintainer, 2026-11-18): "it helps to establish Redis as something we can use outside of Celery workers ... If we ever need caching, boom Redis infrastructure is in place and available." So Redis must start and be reachable whenever `RATE_LIMIT_STORE=redis`, even with `CELERY_ENABLED=false`. The Redis server and its `REDIS_*` settings are shared infrastructure that a later cache can reuse, not something owned by Celery; each user gets its own client on its own box (Decisions 45, 46 and 50).
- **Algorithm: a sliding-window counter on clock-aligned buckets.** OWASP prefers a sliding window or token bucket to fixed windows (https://cheatsheetseries.owasp.org/cheatsheets/Bot_Management_and_Anti-Automation_Cheat_Sheet.html); the `limits` library explains why buckets must be clock-aligned (https://github.com/alisaifee/limits/blob/0492c4fbef45c0f66c88c5feb00cb1270af238fa/doc/source/strategies.rst#L64-L131) and implements it (https://github.com/alisaifee/limits/blob/0492c4fbef45c0f66c88c5feb00cb1270af238fa/limits/strategies.py#L194-L262).
- **Postgres:** an `UNLOGGED` table `rate_limit_buckets (bucket_key, window_start, hits, expires_at)`, primary key `(bucket_key, window_start)`, mapped from its own `RateLimitBucket` class like every table (Decision 28). One `INSERT ... ON CONFLICT DO UPDATE ... RETURNING` adds a hit atomically, and the previous bucket is read in the same short transaction. Keys are stored as a keyed hash (Decision 26), so the table holds no usernames or IP addresses. Old rows are removed by D5's retention job using `expires_at` (two windows after the window starts, indexed), because a hashed key doesn't say which rule, and so which window length, a row belongs to (from the D1 research notes). The limiter commits on **its own connection** (Decision 27): `LogIn` only commits on success, so a failure counted inside the request's transaction would roll back. Alembic writes the `UNLOGGED` prefix itself (https://github.com/sqlalchemy/alembic/blob/db53474a48914b6b228ca85d4f9cd160c2821cd5/alembic/autogenerate/render.py#L280-L282), so `make migration` works.
- **Redis:** one Lua script with the same buckets, expiry replacing cleanup (https://github.com/alisaifee/limits/blob/0492c4fbef45c0f66c88c5feb00cb1270af238fa/limits/resources/redis/lua_scripts/acquire_sliding_window.lua#L1-L45).
- **Login:** count the attempt **before** looking the user up, keyed on the normalised identifier, so the 429 is the same for real and unknown usernames, and a refused attempt runs no bcrypt. On success, clear the username's bucket (NIST SP 800-63B, throttling). Per-username and per-IP buckets stay separate (OWASP Credential Stuffing Prevention). The CLI uses the per-username limit only.
- **Defaults** (settings; only the sign-up figure has an OWASP example, the rest are judgement within the sources' limits):
  - login per username: 10 failures per 15 minutes
  - login per IP: 30 failures per 15 minutes
  - sign-up per IP: 10 attempts per hour (OWASP's example is 3; 10 allows a shared office network)
  - requests per IP: 300 per minute and 5000 per hour
  - requests per API key: the same as per IP
  - request body: 1 MiB
  - requests in flight: 100 per process
  - IPv6 prefix: 64
- **Body size (413):** Starlette 1.7.0's `RequestBodyLimitMiddleware` refuses on `Content-Length` before reading and counts the real bytes, so chunked or understated bodies are caught too (https://github.com/Kludex/starlette/blob/2269e9a08c1edd3dfdea865710f40f84c857b623/starlette/middleware/body_limit.py#L30-L132). `FastAPI(max_body_size=...)` does nothing in 0.142.2 (https://github.com/fastapi/fastapi/blob/78c4324f0c56bc5282a459978779a9e532d19709/fastapi/applications.py#L1053-L1104).
- **Overload (503):** a small app middleware caps requests in flight and answers 503 in the app's JSON shape with `Retry-After`. uvicorn's `--limit-concurrency` also answers 503 (https://github.com/Kludex/uvicorn/blob/3eb9a9ab9af69005c687728097461c1fd2a95db9/uvicorn/protocols/http/h11_impl.py#L227-L235), but counts idle keep-alive connections, sends no `Retry-After`, and can't be proven by the integration tests (Decision 5).
- **No slow-down before refusing:** a server-side delay costs the server more than the attacker (https://cheatsheetseries.owasp.org/cheatsheets/Denial_of_Service_Cheat_Sheet.html).
- **Avoid:** slowapi's `get_ipaddr` trusts `X-Forwarded-For` blindly (https://github.com/laurentS/slowapi/blob/d3442b2e1425a9db535732a0a06248470c7f9fd5/slowapi/util.py#L4-L17).

### D2 Browser-facing

**Use case:** an attacker can't use a logged-in user's browser against them: no stolen cookies, no forged requests, no framing (SEC.D2.*).

- **Cookie:** `__Host-auth_token`, `Secure`, `HttpOnly`, `SameSite=Lax`, path `/`, no `Domain`, no expiry (a browser-session cookie). The 5-minute idle timeout stays (within OWASP's range for high-value apps); an **absolute lifetime** is added (default 8 hours, a setting).
- **CSRF: CSRF tokens, as a signed double-submit cookie** (Decision 6), the token form OWASP marks "RECOMMENDED" when no token is stored on the server (https://cheatsheetseries.owasp.org/cheatsheets/Cross-Site_Request_Forgery_Prevention_Cheat_Sheet.html#signed-double-submit-cookie-recommended).
  - The server sets a `__Host-` CSRF cookie holding a random value and an HMAC signature that ties it to the session (or, before login, to a pre-session value), signed with a key derived from an existing secret, as API-key hashing derives its key from the pepper.
  - Every request that changes something must send the same token in a request header; a missing, mismatched or wrongly signed token gets 403 and changes nothing. The comparison is constant-time.
  - Logging in needs a token too, which blocks login CSRF; logging in or out issues a fresh token.
  - `/public` is exempt: API keys travel in a header browsers never add on their own.
  - Clients read the token from its cookie (it isn't `HttpOnly`, so a frontend's JavaScript can read it) or from a small route that returns it; curl human checks fetch it first, and Swagger UI sends it through a documented header (how, settled at its step). **Settled at Step 2c** (Decisions 57 and 58): clients get the token only from `GET /api/v1/account/csrf-token/`, and from the `X-CSRF-Token` header of a response that logs in or out, so the cookie is `HttpOnly` after all; Swagger UI sends it from its Authorize dialog.
  - `SameSite=Lax` stays as the defense in depth OWASP asks for.
  - Reference implementations: Django's CSRF middleware (https://github.com/django/django/blob/9e2e5a31e2ef2e8673d3c2a38d2a391dbf42cf23/django/middleware/csrf.py#L416-L468) and asgi-csrf, an ASGI double-submit implementation (https://github.com/simonw/asgi-csrf/blob/e23af3215539317707c60266e1b5122a77f026ca/asgi_csrf.py#L142-L226). Whether to use asgi-csrf as a pinned dependency or write the same pattern in this codebase is settled at its step, preferring the existing implementation if it fits (OWASP: "Built-in defenses are generally preferable"). **Settled at Step 2c:** written in this codebase (Decision 54).
- **Headers,** from one outermost pure-ASGI middleware that sets each header only if the route hasn't (OWASP REST Security, security headers table; https://cheatsheetseries.owasp.org/cheatsheets/HTTP_Headers_Cheat_Sheet.html):
  - `X-Content-Type-Options: nosniff`
  - `Content-Security-Policy: default-src 'none'; frame-ancestors 'none'`
  - `X-Frame-Options: DENY`
  - `Referrer-Policy: no-referrer`
  - `Cache-Control: no-store`
  - `Strict-Transport-Security: max-age=63072000; includeSubDomains` (production only)
  - no `X-XSS-Protection`
  - Swagger and ReDoc pages (`/docs`, `/redoc`, `/public/docs`, `/public/redoc`) get only `frame-ancestors 'none'`, because they load CDN scripts.
  - The `secure` package was read and not chosen: its defaults are looser (`frame-ancestors 'self'`, `SAMEORIGIN`).
- **CORS:** none today, so browsers refuse other origins (SEC.D2.AT.J1.A5). For plan 18: an exact allowlist with credentials, never `*` with credentials, because Starlette then echoes back any `Origin` (https://github.com/Kludex/starlette/blob/271c277da0ff64e2048a4d46ecc812b9d61db5f6/starlette/middleware/cors.py#L163-L175).

### D3 What errors and inputs reveal

**Use case:** an attacker learns nothing from errors, timings or the CLI that helps them aim an attack (SEC.D3.*).

- **Debug route:** deleted, as its own docstring asks (`src/app/base/inbound/http/debug/test_error.py`); the development-only `/http_error/` route in `src/app/base/inbound/http/health/router.py` still lets alerting be tested.
- **Login timing:** an unknown username checks the password against a fixed dummy bcrypt hash, so both paths cost the same (OWASP Authentication, "Authentication Responses"). The inactive-account message is kept only after a correct password (Decision 8 weighs it with sign-up). **Settled at Step 3d** (Decision 60): no stored dummy hash; an unknown username hashes the typed password once with the configured hasher, as Django does, so the cost can't drift from the real hasher's.
- **CLI:** check the password rules before looking the user up, the same order as the HTTP login, and use the same dummy hash.
- **SQL injection, log injection:** already handled; their stories get tests that pin the behaviour (a malicious sort field gets 422; a value such as `' OR 1=1 --` is refused or stored as text; a value with a newline stays one JSON log line).
- **`/metrics`, `/openapi.json`, public `/docs`:** production hides `/docs` and `/redoc` for both apps; `/openapi.json` stays (integrators and ZAP use it); `/metrics` answers only on the internal network or with a bearer token (decided at its step). **Settled at Step 3f:** only the private app's pages are hidden (outside development, as before plan 17); the public API's stay everywhere, as its users' documentation (Decision 64); `/metrics` needs a bearer token, `METRICS_TOKEN` (Decision 65).

### D4 Account recovery and trust

**Use case:** a user who forgets a password gets back in, a stolen password alone isn't enough, and a leaked password is refused (SEC.D4.*).

- **Tokens (reset and email verification):** 256-bit random, stored only as an HMAC hash by a hasher of their own under the pepper's sub-key `one-time-token-v1` (`src/app/base/outbound/adapters/hmac_sha256_one_time_token_hasher.py`, built in Step 4a, following the API-key hasher's pattern), single use by one atomic delete, lifetime a setting (reset 30 minutes, capped at 24 hours, the NIST limit for emailed codes; verification 24 hours). Not Django's HMAC tokens or fastapi-users' JWTs: those can't be revoked and several can be live at once (https://github.com/django/django/blob/9e2e5a31e2ef2e8673d3c2a38d2a391dbf42cf23/django/contrib/auth/tokens.py#L84-L122, https://github.com/fastapi-users/fastapi-users/blob/e9c57ff7ff2fd385bb0f6f795b524e9736b64290/fastapi_users/manager.py#L275-L356). Follows https://cheatsheetseries.owasp.org/cheatsheets/Forgot_Password_Cheat_Sheet.html.
- ~~**The email handler makes the token,** never the command: an event's payload is stored in `event_outbox` and kept by default.~~ The command makes the token and the event carries it; the copy in `event_outbox` is an accepted risk (Decision 70).
- **Unverified accounts can't log in** (Decision 10), as Devise does by default: logging in with the right password to an unverified account gets its own message, shown only after the right password, like an inactive account. Asking for a new verification email needs no log-in and answers the same whether or not the address has an account. The retention job deletes accounts never verified, a few days after their link expires. Accounts that exist before plan 17, the seeded accounts and accounts an admin creates count as verified.
- **Breached passwords:** the Have I Been Pwned range API with `Add-Padding: true`; when it's unreachable, a bundled list of about 3,000 passwords of 12 or more characters, cut from SecLists' MIT-licensed top-million file (Django's 20,000-password list has only 190 entries that long). This is what pwned-passwords-django does (https://github.com/ubernostrum/pwned-passwords-django/blob/05c4eeff27500e34e3819c2e48eff6eb10495f4e/src/pwned_passwords_django/api.py#L69-L80). Settings: `BREACHED_PASSWORD_CHECK_ENABLED` (on), the API URL (so an operator can use a mirror).
- **Second factor (TOTP):** 160-bit secret, SHA-1, 6 digits, 30 seconds, accepting the current and previous step; replay blocked by an atomic update of the last accepted step (https://github.com/pyauth/pyotp/blob/98c44b5b3294d7a24fe883622ad9d1e76c0687a1/README.rst#L77-L113); the secret encrypted with AES-256-GCM under a new key in `.secrets`, separate from the pepper (django-otp stores it in plain text: https://github.com/django-otp/django-otp/blob/1c77c58f6785b49da3250b01dedbbc77ed0429ae/src/django_otp/plugins/otp_totp/models.py#L14-L15); 10 recovery codes of 120 bits, hashed, single use; turning it on needs a valid code first. **The password step creates no session,** only a short-lived "second factor pending" row with its own cookie, so a half-logged-in user reaches nothing (django-otp's "verified" flag fails open on any route that forgets to check it: https://github.com/django-otp/django-otp/blob/1c77c58f6785b49da3250b01dedbbc77ed0429ae/src/django_otp/decorators.py#L23). Follows https://cheatsheetseries.owasp.org/cheatsheets/Multifactor_Authentication_Cheat_Sheet.html. Whether to pin pyotp 2.11 or compute the time step ourselves is settled at the step.
- **Password storage** already follows OWASP's recipe (HMAC-SHA384 with the pepper, then base64, then bcrypt at work factor 11; OWASP's minimum is 10): nothing is cut at bcrypt's 72 bytes. Rehashing on a work-factor change and Argon2id are out of scope.
- **Sessions and keys on password events:** a reset, a password change and an admin setting a password each end every session; API keys are left alone, as is the convention (Decision 11).

### D5 Privacy and POPIA

**Use case:** a user can see, correct and delete their personal information, it's kept no longer than needed, and an operator can meet POPIA's duties (SEC.D5.*). This is not legal advice; every legal reading in the notes is marked as one.

- **Export:** ~~`GET /api/v1/account/data/` returns everything held about the user as JSON, plus the operator's list of outside services and the s23(2) line about corrections. Logged as `sensitive_read`.~~ Replaced by Decisions 72 to 78: each module offers its user's rows as a CSV file, downloaded or emailed; who sees the data and the s23(2) line belong to the privacy notice.
- **Deletion:** hard-delete the user row and let the existing cascades remove sessions, API keys and memberships; `created_by_user_id` and `invited_by_user_id` become `SET NULL`; the last-Owner choice (hand over, or tick "also delete the organizations I'm the last Owner of"); outbox rows naming the user are deleted; a confirmation email meets Regulation 3.6. Backups can't be edited: they are kept a short fixed time, and a restore re-applies deletions (OWASP Multi-Tenant Security: reapply retention rules on restore).
- **Retention:** one CLI command, `retention purge`, run by cron (Celery beat optional). Defaults, each a setting: sessions at expiry, rate-limit buckets after their window, expired invitations after 30 days, relayed outbox rows after 7 days, deactivated accounts after 365 days, the admin record after 1 year, backups after 30 days. Production logs are limited by Docker's own log rotation instead (Decision 18).
- **Logs:** the human maintainer's compromise stands (any personal field may be logged). The protection is around the logs: Docker's own log rotation on the `app` and `worker` services, so production logs can't grow for ever (Decision 18), and the console email sender refused in production. Loki and Grafana run only in development and stay as they are.
- **Privacy notice:** ~~`APP_PRIVACY_NOTICE_URL` setting, returned by a public route, and each account records the notice version it signed up under~~ (the version dropped by Decision 69; the setting and the route by Decision 81: the notice is copy, a link on plan 18's sign-up page).
- **Breach runbook:** a CLI command lists accounts touched in a time window, from the admin record and logs; a documented email notice with what s22(5) asks for; the runbook links the Regulator's eServices portal, where the organisation and its Information Officer must already be registered.

### D6 Who may do what

**Use case:** a leaked API key reaches as little as possible, and an operator can trace what admins did (SEC.D6.*).

- **Scoped keys (deferred to a future plan by Decision 17; kept here as its starting point):** two new columns on `api_keys`: `organization_id` (null means "every organization I belong to"; deleted with its organization) and `access` (`read` or `read_write`). Modelled on GitHub fine-grained tokens (one resource owner) and Stripe's None/Read/Write. **Every public route declares its access in code,** and one test walks every route and fails if one declares nothing or declares `read` on a method that changes something (deny by default: https://cheatsheetseries.owasp.org/cheatsheets/Authorization_Cheat_Sheet.html; django-oauth-toolkit infers it from the method instead: https://github.com/django-oauth/django-oauth-toolkit/blob/285ba9c38306bccf798cc4f9fe64fbbae8659e40/oauth2_provider/contrib/rest_framework/permissions.py#L69-L86). A key's limits only narrow its owner's current role, never widen it. Whether `organization_id` lives on `api_keys` (a base table pointing into a module) or in a link table owned by Organizations is settled against the import rules at the step.
- **Admin record:** an insert-only `audit_events` table (id, time, actor, actor kind, OWASP Logging Vocabulary event name, target, organization, details, source IP, user agent, request id), written in the same transaction as the change, with no foreign key to `users`, so deleting a user never touches it. Updates, deletes and truncates are refused by triggers whose SQL lives in a readable source module (`AGENTS.md` 4.7); the retention purge goes through one deliberate function. Read by platform admins only. Unlike django-auditlog, it stores ids, not email addresses (https://github.com/django-commons/django-auditlog/blob/6a2a88f90f908b7d2aa9aa9e62a077a4c330cb18/auditlog/models.py#L339-L389), and takes the IP address from the trusted-proxy rule, not the leftmost `X-Forwarded-For` (https://github.com/django-commons/django-auditlog/blob/6a2a88f90f908b7d2aa9aa9e62a077a4c330cb18/auditlog/middleware.py#L20-L37).

### D7 Running it safely (always last)

**Use case:** an operator can deploy without known-vulnerable dependencies, readable secrets, plain-text traffic or untested backups (SEC.D7.*).

- **pip-audit:** fix the 29 findings first; then the hook and a CI step block, with a scheduled weekly CI run; each accepted finding sits in the script as `--ignore-vuln ID  # reason, review by YYYY-MM-DD` (pip-audit has no reason field: https://github.com/pypa/pip-audit/blob/9bd0eff568298f4fbdecfd4477d9463dba8e6393/README.md#L246-L256); a network failure fails the run instead of being hidden.
- **Secrets (deferred to a future update by Decision 12; secrets stay in `.secrets` merged into `.env`; kept here as the starting point):** pydantic-settings' `secrets_dir="/run/secrets"` plus Docker Compose file secrets in production; local development keeps `.secrets`. Compose file secrets are plain mounts, not encryption (OWASP Docker Security, rule 12): they take secrets out of the environment and the project folder, nothing more (Decision 12).
- **Production compose (deferred to a future build by Decision 13, which records what it would gain; the Docker setup stays as it is):** a `docker-compose.prod.yml` override without `--reload`, without the development tools (Flower, Redis Commander, Adminer, Grafana's default login), with `no-new-privileges`, `cap_drop: [ALL]`, resource limits, images pinned by digest, and the app connecting as a non-superuser role (Decision 13).
- **TLS: an optional nginx and certbot service, off by default** (Decision 14). One new service in `docker-compose.yml` behind a Compose profile (`https`), so `make upd` and every existing service are unchanged; a `make` target turns it on. On a host that already provides HTTPS (a cloud platform's load balancer) it stays off. On a plain server it ends HTTPS with a Let's Encrypt certificate that certbot renews automatically. Locally it uses a self-signed certificate (browsers warn unless a local certificate authority such as mkcert is installed). When on, nginx listens on ports 80 and 443 on every network address, because that is its job; everything behind it keeps listening on `127.0.0.1`. The nginx config does what any proxy in front must do, and `docs/wiki/content/docker-deployment/production-deployment.md` lists the same requirements for operators who use their host's proxy instead: end HTTPS with a certificate that renews; refuse plain HTTP to the API rather than redirect it, where the host allows; time out requests sent too slowly; set `X-Forwarded-For`, with its own address in `APP_TRUSTED_PROXIES`. The app sends HSTS itself, so there's one place to change it. The original author planned no proxy (his compose file ran only the app and Postgres, and his `ROOT_PATH` setting exists for running behind someone else's); because this service is optional and off by default, his design still works unchanged, and uvicorn's deployment docs recommend exactly this, nginx in front, when self-hosting.
- **Backups:** ~~`pg_dump -Fc` daily, encrypted to a public key, 30 copies, plus `pg_dumpall --globals-only` for roles; restore with `pg_restore --single-transaction --clean --if-exists`, then re-apply deletions; the restore is a human check into a fresh stack.~~ The operator's cloud provider's managed backup, with no code in the template (Decision 85).
- **CI:** ~~actions pinned by commit SHA and a `permissions:` block (https://cheatsheetseries.owasp.org/cheatsheets/CI_CD_Security_Cheat_Sheet.html).~~ Deferred to the roadmap (Decision 86).

### Deliberately out of scope

- The second factor (TOTP, recovery codes, the admin reset): deferred to a future plan (Decision 17); its design under D4 is the starting point.
- A secret store (Docker Compose secret files): deferred to a future update (Decision 12); secrets stay as they are.
- A production compose file (no `--reload`, no development tools, a non-superuser database role, container hardening, images pinned by digest): deferred to a future build (Decision 13, with what it would gain).
- Scoped API keys (one organization, read-only): deferred to a future plan (Decision 17); their design under D6 is the starting point.
- Email verification with the pending email change, the breached-password check, the admin record (`audit_events`), the optional nginx and certbot service, the privacy-notice version per account, most of the retention schedule, and the breach-listing CLI command: deferred by Decision 69, to keep plan 17 within what one developer can maintain; their designs above are the starting point.
- Passkeys (WebAuthn): after plan 18's frontend.
- Argon2id and rehash-on-login.
- Removing the password composition rule (NIST and ASVS 6.2.5 advise against composition rules; noted, not redesigned).
- The non-owner database role for the whole app beyond what D7 needs, and row-level security: plan 14, parked.
- Tamper-evident hash chaining of the admin record (optional; OWASP Logging suggests it).
- The race on the last-Owner check (no `FOR UPDATE`): an Organizations fix, not a security story.
- Legal advice: the operator remains the responsible party.

## Decisions for the human maintainer

All decided so far; each says who decided it and when. Each is taken one at a time, in this order, before its domain starts. Every option gives its short- and long-term trade-off and a score out of 10 for long-term maintainability, flexibility and readiness for complexity (`AGENTS.md` 4.10).

1. **Commit cadence.** **Decided: (a)**, by the human maintainer, 2026-11-18. (a) One commit per domain, after its human checks: 7 commits, each reviewable, releasable on its own. Score 8. (b) One commit at the end, the default in `AGENTS.md` 1.4: one review of about 100 TDD cycles, nothing protects production until the last one. Score 4. *This amends `AGENTS.md` 1.4's "a commit closes a whole plan" for plan 17 only. Step 0's shared groundwork commits with D1.* **Condition** (the human maintainer, 2026-11-18): "Only if the app can run properly after each commit. Commits should never reduce system functionality." So every domain's commit leaves the app fully working, with every existing route, CLI command and worker task behaving as before except where a story deliberately changes it; a domain that can't be finished that way is split until it can. **When to commit stays the human maintainer's call** (2026-12-08): "I told you I as the human maintainer decide when to commit. I try sometimes ask us to commit an entire plan, sometimes only part of a plan. In this case, continue executing on the plan, build the RED/GREEN code, test etc. I will tell you when we are ready to commit. We could have committed after D1, but I have decided that I want you to continue adding RED/GREEN code/test runs as I review the code that is already recorded as having all green tests in the user stories" (one word's spelling corrected for the spellchecker). So the AI agent keeps building domain after domain, and proposes no commit until asked.
2. **Unsafe production settings.** **Decided: (a)**, by the human maintainer, 2026-11-18. (a) Refuse to start, naming the setting: loud, matches the existing short-secret check, may annoy someone testing production mode locally. Score 9. (b) Log a warning and start: easy to miss, as Django's checks show. Score 4. Recommended: (a).
3. **Lockout.** **Decided: (a)**, by the human maintainer, 2026-11-18. (a) Throttle only, never lock (as the stories say), with password reset as the escape hatch: an owner is never shut out by an attacker. Score 8. (b) Permanent lockout after N failures until an admin unlocks (OWASP Authentication, django-axes's default): stronger against slow guessing, but an attacker can lock out anyone whose username they know. Score 5. Recommended: (a).
4. **Request windows.** **Decided: (a)**, by the human maintainer, 2026-11-18. (a) Per minute and per hour: one write per window per request on Postgres. Score 8. (b) Minute, hour and day, as in the Node baseline: a third write on every request for little extra protection. Score 6. Recommended: (a).
5. **Overload guard.** **Decided: (a)**, by the human maintainer, 2026-11-18. (a) An app middleware with a limit on requests in flight: 503 in the app's JSON shape with `Retry-After`, proven by integration tests. Score 8. (b) uvicorn's `--limit-concurrency`: no code, but counts idle connections, plain-text 503, no `Retry-After`, untestable here. Score 5. Recommended: (a).
6. **CSRF defense.** **Decided: (c), CSRF tokens, as a signed double-submit cookie**, by the human maintainer, 2026-11-18, over the recommended (a): "CSRF is the best choice", because tokens are the long-standing industry convention (the default in Django, Rails, Laravel, Spring Security and ASP.NET) and the easiest to research and troubleshoot. This decision set the plan's ground rule on tried and tested conventions. (a) Fetch Metadata with an Origin fallback: no client changes, covers login CSRF; endorsed by OWASP for modern-browser apps, but newer (all major browsers since March 2023; Go's standard library since 2025). Score 8. (b) A required custom header: simple, but every client must send it; a secondary technique in OWASP's sheet. Score 6. (c) Signed double-submit tokens: the most proven; every client fetches and returns a token. Score 7.
7. **Breached-password check when the switch is off.** **Decided: (a)**, by the human maintainer, 2026-11-18. (a) Off means off: no API call and no bundled list, matching "some users might want a password on the breach list". Score 7. (b) The bundled list keeps running when only the API is switched off: still blocks the most common passwords. Score 6. Recommended: (a), because the human maintainer's reason for the switch was convenience for customers.
8. **Enumeration through sign-up and profile edit** (email address and phone number taken). **Decided: (a), accept**, by the human maintainer, 2026-11-18; (b) is not planned. (a) Accept, limited by D1's sign-up limit, and record it in D3's threat model: no change to the original sign-up. Score 6. (b) Once email verification exists, sign-up always answers "check your email" and emails the existing owner instead: closes it, but changes the original author's sign-up and every client. Score 7. Recommended: (a) now, with (b) noted for after D4.
9. **The mandatory phone number** (POPIA s10). **Decided: (b), keep it required**, by the human maintainer, 2026-11-18, over the recommended (a): "this repo will be used for many things in small enterprise. Probably whatsapp interactions too. A phone number is mandatory for business transactions in South Africa." So collecting it is part of the purpose; SEC.D5.T6 is accepted with that reason, and the optional-phone story was removed before it was ever built. (a) A setting that makes it optional (`APP_PHONE_NUMBER_REQUIRED`, default true): additive, the operator decides. Score 7. (b) Keep it required and record why in D5: no change. Score 5.
10. **Unverified accounts.** **Decided: no log-in until verified**, by the human maintainer, 2026-11-18, after the options were re-scored under the ground rule (Devise's default, django-allauth's "mandatory"): the verification link activates the account; an account never verified is deleted by the retention job a few days after its link expires, freeing its username and email; accounts that exist before plan 17 count as verified. It also fully closes the API-key takeover (SEC.D4.T10). The original options, as first scored: (a) Can log in, but reach only an allow-list: a user can fix a mistyped email. Score 8. (b) Can't log in until verified (OWASP's strict view): simpler rule, but a typo in the email locks the user out. Score 6. Recommended: (a).
11. **API keys on password events.** **Decided: password events end sessions, never API keys**, by the human maintainer, 2026-11-18, after re-scoring under the ground rule (GitHub's personal access tokens, Stripe's keys and Django REST framework's tokens all survive a password change or reset). A user revokes their own keys; an admin who deactivates an account stops every key at once. The original options, as first scored: (a) A reset and an admin set-password revoke the user's API keys; an ordinary password change doesn't: closes the pre-signup takeover without breaking integrations on every change. Score 7. (b) Every password event revokes keys: safest, but integrations break whenever a user changes their password. Score 6. Recommended: (a).
12. **Secret store.** **Deferred to a future update**, by the human maintainer, 2026-11-18: "Lets not mess with secrets because it will affect our entire workflow when we have not even shipped version 1 of the template. Lets be pragmatic and defer this secrets management decision to a future update. Keep secrets system as it is now." SEC.D7.OP.J1.A2 is greyed out; its "no secret in a log" criterion moved to SEC.D5.SY.J1.A2, which isn't deferred. The production checks on placeholder and empty secrets (SEC.D7.OP.J1.A3, Decision 2) stay: they validate today's secrets without changing how they're stored. The options, as scored: (a) Docker Compose file secrets read through `secrets_dir`: works on one machine, no new service. Score 7. (b) A cloud secret manager or Vault: stronger, but a mandatory outside service, against `AGENTS.md` 4.1. Score 5. Recommended: (a), with (b) documented for forks.
13. **Production compose file.** **Deferred to a future build**, by the human maintainer, 2026-11-18: "If we tinker with this, we could cause delays in shipping version 1. We are already used to the current docker set up. We should not add another element of uncertainty. If it ain't broke, don't fix it. We can revisit this in future builds but you must make sure to document what the benefit really is." SEC.D7.OP.J3.A1 is greyed out. **What it would really gain, for when it's revisited** (each item is today's setup, then what a production file would change):
    - **Speed under load.** Production starts uvicorn with `--reload`, which uvicorn's docs say is for local development, and which can't be combined with `--workers` (https://github.com/Kludex/uvicorn/blob/3eb9a9ab9af69005c687728097461c1fd2a95db9/docs/deployment/index.md). So the app runs as one process on one CPU core however big the server is, and spends effort watching files. Without `--reload`, several workers use every core.
    - **A deploy that can't change itself.** With `--reload`, any file written into the code folder restarts the server running that file; without it, the running code only changes on a deliberate deploy.
    - **Already true today, so not a gain** (corrected on 2026-11-18; I first listed these as production gains, which was wrong): Flower, Redis Commander, Adminer, Grafana (with its admin/admin login), Loki, promtail (with the Docker socket) and Prometheus run only in development. They sit in the `development` and `celery-development` Compose profiles, which `scripts/makefile/docker_env.sh` switches on only when `ENVIRONMENT=development`, so a production stack never starts them.
    - **A password on Redis.** Redis runs in production whenever Celery is on (the `celery` profile) and has no password; today only its `127.0.0.1` binding protects it.
    - **One bug doesn't become the whole database.** The app connects to Postgres as the superuser. A superuser can read and change every table, drop the database, and run operating-system commands on the database server through `COPY ... FROM PROGRAM` (https://www.postgresql.org/docs/current/sql-copy.html). With its own limited role, one SQL injection or app bug reaches only the app's own tables.
    - **A broken-into container can do less.** Dropping the Linux capabilities the app, worker, database and Redis containers don't need, and `no-new-privileges`, shrink what someone who breaks into one can do next.
    - **The same deploy every time.** An image pinned by digest can't change under the same tag, so a deploy that worked last week runs exactly the same code today.
    - **How much this matters:** little while the template runs on a laptop or a private server, and most of it is already softened by every port listening on `127.0.0.1`. It matters once the app serves real customers on a server other people can reach.

    The options, as scored: (a) A `docker-compose.prod.yml` override: production settings visible in one file, the development file unchanged. Score 8. (b) One file with environment switches: fewer files, more conditionals. Score 5. Recommended: (a).
14. **TLS reverse proxy.** **Decided: ship an optional nginx and certbot service, off by default**, by the human maintainer, 2026-11-18, replacing the same day's "ship no proxy; document what it must do": "Lets implement this rather than expect a 3rd party to guarantee that we wont be caught with our pants down." A Docker Compose profile turns it on: on a host that already provides HTTPS it stays off and nothing changes; on a plain server, nginx ends HTTPS with a free Let's Encrypt certificate that certbot renews; locally, the same nginx uses a self-signed certificate. It adds one service and changes none of the existing ones (Decision 13 still holds). nginx with certbot is the long-standing convention, as the ground rule asks. Two limits, stated plainly: Let's Encrypt is itself a third party (any certificate browsers trust comes from a certificate authority), and the Let's Encrypt half can only be proven on a real server with a real domain name, so that human check waits until one exists. The earlier decision, kept for the record: ship no proxy; document what it must do, after re-scoring under the ground rule and Decision 13. Why: the original author planned no proxy (his last `docker-compose.yml` ran only the app and Postgres, on `127.0.0.1`; his `ROOT_PATH` setting is for running behind someone else's proxy); uvicorn's deployment docs say a managed environment already provides the proxy and recommend nginx when self-hosting (https://github.com/Kludex/uvicorn/blob/3eb9a9ab9af69005c687728097461c1fd2a95db9/docs/deployment/index.md); and templates that do ship one put it in a separate production compose file (FastAPI's full-stack template ships Traefik in `compose.deploy.yml`: https://github.com/fastapi/full-stack-fastapi-template; cookiecutter-django ships Traefik and nginx: https://github.com/cookiecutter/cookiecutter-django), which Decision 13 deferred. The options, re-scored: (a) document the requirements, ship no proxy: no Docker change; nothing tests the operator's proxy. Score 7. (b) ship nginx, the convention, with certbot: a new container and certificate renewal before version 1.0. Score 6. (c) ship Caddy: less conventional, also a new container. Score 5. *First scored, before the ground rule: Caddy 8, nginx 6, Traefik 5.*
15. **Scope for existing API keys.** **Deferred with scoped API keys (Decision 17).** (a) `read_write` and every organization: existing integrations keep working; new keys default to `read`. Score 7. (b) `read` for existing keys: fails closed, silently breaks integrators (pre-1.0, one CHANGELOG line). Score 6. Recommended: (a).
16. **Human checks with pen-testing tools.** **Decided: (a)**, by the human maintainer, 2026-11-18: curl does most checks, and each domain ends with the tools that prove what curl can't (oha for D1, ZAP's passive scan for D2 and D3, sqlmap for D3; testssl.sh once a deployment has HTTPS). ZAP and sqlmap run only against a throwaway stack. (a) Use them (oha, ZAP, sqlmap, testssl.sh; about 1.3 GB, mostly ZAP's image): the checks attack the app as an attacker would. Score 8. (b) curl only: lighter, but proves only what the checks were written to send. Score 6. Recommended: (a). **Amended 2026-12-07** by the human maintainer, for ZAP: "Human tests with OWASP ZAP would have to be run against both a developments stack (not throw away), production (local) and production (remote). THe same way human checks run on the dev stack and not a throw away". And, the same day: "Applies to ZAP and any other pen testing or other cybersecurity tools". So every tool's human checks (oha, ZAP, sqlmap, testssl.sh, and any added later) run where every other human check runs, never against a throwaway stack: D2's passive scan against the development stack (check 8), and the same scan against a local production stack and a remote production server in D7's checks, once those exist. sqlmap and ZAP's active mode change and delete rows on purpose, so how each of their checks is kept safe on a stack with data (what they're sent, with which session, and what is read back afterwards) is settled at D3, before any of them is written. **Settled by Decision 67:** they attack the local development stack only, never a production or remote one, and a check that may have changed data ends with `make down` and `make upd`, which start a fresh, freshly seeded database.
17. **What to defer so the plan fits two to four weeks for a solo developer.** **Decided** by the human maintainer, 2026-11-18, item by item:
    - **The second factor (SEC.D4.US.J2.A3, SEC.D4.US.J3.A1, and the second-factor emails in SEC.D4.SY.J1.A1): deferred to a future plan.** Greyed out in the stories file. Until then a correct stolen password logs in, made rarer by the breached-password check. Its design above stays as the starting point.
    - **Scoped API keys (SEC.D6.IN.J1.A1, A2): deferred to a future plan.** First chosen for plan 17, then deferred the same day once the fix was spelled out. The human maintainer: "API keys are user scoped and have same authorizations as a user. Organization security is already taken care of by the fact that organizations determine who their members and admins are and public API endpoints for API keys only has READ and no WRITE endpoints. We should not overcomplicate a codebase for a small enterprise." Recorded for accuracy: a key can make one change, revoking its owner's own keys (`DELETE /public/v1/api-keys/{id}/`); that stays an accepted risk until the stories return. Decision 15 is deferred with them.
    - **The optional phone number: not built** (Decision 9).
    - **The privacy-notice route (SEC.D5.US.J2.A1): built in plan 17, backend only.** *Replaced by Decision 81: no setting and no route; the notice is copy on plan 18's sign-up page.* "We can always frontload any backend work now because the front end will be ready by the time we are done with security plan 17." Showing it comes with plan 18.
    - **The Redis rate-limit adapter: a priority, never deferred** (see D1's design).
18. **Limiting production logs.** **Decided: (a)**, by the human maintainer, 2026-11-18. Production logs are the `app` and `worker` containers' own output, which Docker keeps with no rotation by default, so with personal information in them (SEC.D5.SY.J1.A2) they would be kept for ever, against POPIA s14. (a) Docker's own log rotation: a `logging:` block on `app` and `worker` in `docker-compose.yml` (for example 10 files of 50 MB each); the limit is by size, not by days; no new service, and Loki and Grafana, which run only in development, stay as they are. Score 7. (b) Leave Docker as it is and document that the host must rotate logs. Score 5.
19. **One guest list for `X-Forwarded-For`, not two.** **Decided: (a)**, by the human maintainer, 2026-11-19. uvicorn 0.54.0 runs its own proxy-header handling by default (`proxy_headers=True`), trusting `127.0.0.1` and `::1` unless `FORWARDED_ALLOW_IPS` says otherwise (https://github.com/Kludex/uvicorn/blob/3eb9a9ab9af69005c687728097461c1fd2a95db9/uvicorn/config.py#L361-L365). Left on, it would believe a header from the same machine before the app's own `APP_TRUSTED_PROXIES` is asked. (a) `--no-proxy-headers` on the uvicorn line in `docker-entrypoint.sh`, so `APP_TRUSTED_PROXIES`, proven by `tests/base/integration/with_infra/main/test_trusted_proxies.py`, is the only list: one flag on the original author's start command, a small, deliberate exception to Decision 13. Score 8. (b) Drop the in-app list and use uvicorn's `FORWARDED_ALLOW_IPS` alone: uvicorn's convention and no code, but no test of ours can prove it, since the tests never run uvicorn. Score 6. (c) Leave both lists: no change, but connections from the same machine skip ours. Score 4. The README's local `uvicorn ... --reload` command is the original author's and stays as written (`AGENTS.md` 3.4).
20. **What the production safety check refuses, and where it runs.** **Decided: (a)**, by the human maintainer, 2026-11-19, after the whole wiki was read for settings that are fine in development but unsafe in production. With `ENVIRONMENT=production`, the app refuses to start, naming every problem at once, when: `COOKIE_SECURE=false`; `COOKIE_HTTPONLY=false`; `APP_DEBUG_MODE=true` (which also mounts `/http_error/`); `JWT_SECRET` or `PASSWORD_PEPPER` still starts with `env.example`'s `REPLACE_THIS_WITH_`; `POSTGRES_PASSWORD` is `env.example`'s `password`; `EMAIL_USE_CONSOLE=true` (the console sender writes every email into the log, and its code default is also true); `SQLA_ECHO=true` (writes every SQL statement and its values, such as password hashes, into the log). It runs in all three programs: the web app, the worker (which sends emails) and the CLI. Deliberately left out: an empty `REDIS_PASSWORD` (giving Redis a password needs the Docker change Decision 13 deferred), `APP_LOGGING_LEVEL=DEBUG` (noisy, not dangerous) and `COOKIE_SAMESITE=none` (plan 18's frontend may need it). (a) as above. Score 8. (b) Keep the first five checks and add the rest in Steps 5g and 7c, in the web app only. Score 5. **Not detectable by the app, so documented instead** (deployment wiki page, in D1's commit): a missing `ENVIRONMENT` defaults to `development` and skips the check; the seed data creates a super admin with a published password and working API keys, so a development database must never be reused in production; a bare `docker compose up` after editing `.secrets` reuses a stale `.env`.
21. **The example database password's name in the production safety check.** **Decided: (a)**, by the human maintainer, 2026-11-20. ruff's S105 rule treats any text assigned to a name containing "password" as a possible hard-coded secret. `_EXAMPLE_POSTGRES_PASSWORD = "password"` (`src/app/base/main/config/production_safety.py`) is not a secret: it is `env.example`'s public value, the one the check refuses. (a) Keep the name, with a one-line `# noqa: S105` saying why: the name says exactly what the value is. This is an exception to `AGENTS.md` 5.5 (fix the content, not the linter) and 4.4 (never suppress a lint error), granted by the human maintainer for this one line. Score 8. (b) Rename it `_ENV_EXAMPLE_POSTGRES_VALUE`, which S105 doesn't flag: no suppression, but the name says less. Score 6. For the record: the AI agent first recommended (a) without naming the conflict with 5.5. It was then renamed under (b), and the human maintainer restored (a): "_EXAMPLE_POSTGRES_PASSWORD actually works better semantically".
22. **Where the production safety check gets its settings.** **Decided: (a)**, by the human maintainer, 2026-11-23. (a) One helper, next to the check, loads the checked settings from the environment, as a deployment sets them. Each program calls it with one line at its start: `make_app_with_public_api` for the web app, `celery_app.py` as the worker imports it, and `root_group` before the CLI builds its container. The original author's `make_app` stays untouched, so the README's local `uvicorn app.base.main.run:make_app` skips the check, which only matters in development. Settings a test passes in by hand don't go through the check. Score 8. (b) Each program passes in the settings objects it runs with: it checks exactly those objects, but there are three different call sites, and the worker loads its settings in two places. Score 6.
23. **Whether a refused attempt still counts.** **Decided: (a)**, by the human maintainer, 2026-11-25: "Every request also gives us insight into edge cases like a user making automated requests by mistake or a bad actor flooding the server with requests." (a) Every attempt counts, refused ones too, as django-ratelimit (https://github.com/jsocol/django-ratelimit/blob/e1130454337f4fd77c0cee98ff9e2d842388f85b/django_ratelimit/core.py#L231-L263) and express-rate-limit (https://github.com/express-rate-limit/express-rate-limit/blob/f2fbded251a5c2186c244b612dabee970f5ad3c1/source/rate-limit.ts#L431) do: each store only adds a hit and reads two counts back, and the sliding-window sum is one function in the core, so it can't drift between stores. A script that keeps going after its 429 keeps itself blocked. Score 8. (b) Only allowed attempts count, as the `limits` library's Redis script does (https://github.com/alisaifee/limits/blob/0492c4fbef45c0f66c88c5feb00cb1270af238fa/limits/resources/redis/lua_scripts/acquire_sliding_window.lua#L31-L45): the check and the add must happen together inside each store, so the sum is written three times (SQL, Lua and the test fake). Score 5.
24. **The shape of the limiter's port.** **Decided: (a)**, by the human maintainer, 2026-11-25. (a) Two pieces, like nginx's `limit_req_zone` (which only holds counts) and its `limit_req` rule (which decides): a `RateLimitStore` port that only stores (`add_hit` returns this window's and the previous window's counts; `clear`), and one `RateLimiter` service in `src/app/base/core/common/services/` that works out the windows, does the sum and answers allowed or refused with a fixed `Retry-After`. A new store is two methods with no arithmetic, and the unit tests' in-memory fake runs the real rules. Score 8. (b) One `RateLimiter` port, as this plan first said, each store calling a shared helper: one class fewer, but every store and the fake must work out the windows the same way. Score 6.
25. **Whose clock sets the windows.** **Decided: (a)**, by the human maintainer, 2026-11-25. The app's clock, as all three references use theirs; the question was how `RateLimiter` gets it, since the import rule "cqrs: common must not import commands" keeps `core/common` from using `UtcTimer` (`src/app/base/core/commands/ports/utc_timer.py`). (a) A new `UtcClock` port in `src/app/base/core/common/ports/`, the same shape as `UtcTimer`, which the existing `SystemUtcTimer` already fits: one small file, the original author's code untouched. Score 8. (b) Move `UtcTimer` into `core/common`: no duplicate, but it changes the original author's code and every file that imports it. Score 5. (c) Every caller passes the time in: no new port, but three places to get time right. Score 5.
26. **How a count's key is stored.** **Decided: (a)**, by the human maintainer, 2026-11-25. A key such as `login-per-username:alice` holds a username or an IP address, which POPIA asks us to keep to a minimum. (a) A keyed hash, HMAC-SHA256 with its own sub-key derived from the pepper (label `rate-limit-v1`), through a new `RateLimitKeyHasher` port and `HmacSha256RateLimitKeyHasher` beside `HmacSha256ApiKeyHasher`; `RateLimiter` hashes once, before any store sees the key. Without the pepper nobody can turn a stored hash back into a caller; changing the pepper only resets every count. Score 8. (b) Reuse `ApiKeyHasher`: no new code, but one secret for two purposes, against that file's own key-separation comment. Score 4. (c) A plain SHA-256: there are only about 4 billion IPv4 addresses, so a laptop could reverse every hash in minutes. Score 5. (d) Keys as they are: easiest to debug, but the table and Redis would hold personal information. Score 4.
27. **How the Postgres store gets its own connection.** **Decided: (a)**, by the human maintainer, 2026-11-25. The login only commits on success, so a failure counted inside the request's transaction would be rolled back. (a) Each call opens a short session from the app's existing `async_sessionmaker` and commits at once, SQLAlchemy's session-per-operation pattern; the store is one shared object, so the request-limit middleware (1g) can use it before any request scope exists. Under a real flood, counts and queries share `SQLA_POOL_SIZE`. Score 8. (b) A third per-request session, typed like `AuthAsyncSession`: holds a connection for the whole request, and middleware can't reach it. Score 6. (c) A separate engine and pool with its own size setting: isolation we don't need yet, and easy to add later. Score 6.
28. **Where the rate-limit stores live.** **Decided: (a)**, by the human maintainer, 2026-11-25, after asking how rate limiting is shared the way email is. Rate limiting is used by many use cases (login over HTTP and the CLI, sign-up, every route, every API key, possibly a module's own use case later), but that reuse comes from the port and the service in `base`'s core, which every unit may import; nothing imports a store. The counts table persists `base`'s concept, so its adapter is `base`'s infrastructure, like `SqlaApiKeyRepository`; the service, port, store, mapping and migration change together, so they stay in one unit; and the Postgres engine already lives in `base`, so the Redis connection (1k) joins it there for a later cache to reuse. A separate "abuse prevention" module isn't possible: `base`'s login needs the limiter, and `base` may not import a module ("units depend only on the units below them"). (a) Both stores in `src/app/base/outbound/adapters/`. Score 8. (b) Both in `shared`, as this plan first said: `shared` would get its first table, against its "stores nothing" docstring, and the store would lean on `base`'s engine for everything. Score 6. (c) Postgres in `base`, Redis in `shared`: one capability in two places. Score 4. **Counters, with a class** (the human maintainer, 2026-11-25): the table holds one row per caller per window (a tally, as nginx, django-ratelimit and express-rate-limit keep), not one row per attempt; a log of attempts grows with the very flood it exists to stop and keeps more personal data, and insight belongs in the request logs, Prometheus and D6's admin record. Every table in this repository has an explicitly declared class, so the row is `RateLimitBucket` (`src/app/base/outbound/adapters/rate_limit_bucket.py`), an infrastructure record like `OutboxMessage`, mapped like every other table.
29. **A caller address that isn't an IP address.** **Decided: (a)**, by the human maintainer, 2026-11-25. uvicorn doesn't check that the caller's address is an IP address (a Unix socket gives `unix:`; Starlette's test client gives `testclient`). (a) Anything that isn't an IP address shares one bucket, `unknown`, as the D1 research notes recommend: nobody gets a fresh, empty count by sending different text, and a misconfigured proxy shows up loudly, as everyone behind it limited together. Score 8. (b) Return it unchanged, as express-rate-limit does: any text that varies per request is a fresh count. Score 5. Step 1a first returned it unchanged; this was corrected with its own RED and GREEN.
30. **What a successful login does to the per-IP count.** **Decided: (a)**, by the human maintainer, 2026-11-26. Every attempt counts (Decision 23), so successful logins would fill the per-IP count too. (a) A successful login gives back its one hit (`RateLimiter.refund`, the store's `remove_hit`), so the per-IP limit counts failed logins only and an office or school sharing one IP address isn't limited at 9 am; only one hit comes back, never the whole count, so an attacker with one real account can't wipe their failed guesses by logging into it in between. It is express-rate-limit's `skipSuccessfulRequests`, and the D1 research notes' recommendation. The sign-up limit (1f) never refunds. Score 8. (b) Successful logins count against the IP limit too: a shared IP address is limited by ordinary users at busy times. Score 4. (c) Check the count first, and add only failures afterwards: in the gap between the check and the add, parallel guesses all see "under the limit". Score 5.
31. **How the login limits attach to login.** **Decided: (a)**, by the human maintainer, 2026-11-26. (a) A wrapper, `RateLimitedLogIn` (`src/app/base/outbound/auth_ctx/handlers/rate_limited_log_in.py`), around the original author's `LogIn`, which stays unchanged (`AGENTS.md` 3.1): it counts the attempt against the username and the IP address and refuses with 429 before `LogIn` runs; on success it clears the username's count and refunds the IP address's hit (Decision 30); on failure both hits stay. The route asks for `RateLimitedLogIn` instead of `LogIn` and passes in the caller's IP bucket, because a handler in `outbound` mustn't import `inbound/http`. Deleting the wrapper and that route line gives back the original login. Score 8. (b) The limits inside `LogIn`: no new class, but authentication and abuse limiting tangled in a class of the original author's, and every existing `LogIn` test changed. Score 5.
32. **What the per-username count is keyed on.** **Decided: (a)**, by the human maintainer, 2026-11-26. (a) What was typed, tidied the way `LogIn` tidies it (an email address trimmed and lowercased by the `Email` value object, a username exactly as typed), counted before any lookup: the answer never depends on whether an account exists, so the limit can't be used to discover accounts (SEC.D3.T4). The cost: an attacker who knows both identifiers of one account gets two counts, 20 guesses per 15 minutes instead of 10 by default; bounded, and the per-IP limit applies on top. Score 8. (b) Look the account up first and count by its id: one count per account, but an instant 429 on the email after 10 failures on the username tells an attacker the two belong together, and every refused attempt still costs a query. Score 5.
33. **How the rate-limit settings are named and grouped.** **Decided: (a)**, by the human maintainer, 2026-11-27. (a) One `RateLimitSettings` class with the prefix `RATE_LIMIT_`, like `ALERT_` and `API_KEY_` (`src/app/base/main/config/settings.py`). Fields arrive with the step that uses them, each with a `Field(ge=1, ...)` check, a loader test (`AGENTS.md` 2.3) and an `env.example` entry. Step 1d added `RATE_LIMIT_LOGIN_PER_USERNAME` (10), `RATE_LIMIT_LOGIN_PER_IP` (30), `RATE_LIMIT_LOGIN_WINDOW_S` (900, also the fixed `Retry-After`) and `RATE_LIMIT_IPV6_PREFIX_LENGTH` (64, between 1 and 128). Score 8. (b) Spread the fields over existing classes (`APP_IPV6_PREFIX_LENGTH` beside `APP_TRUSTED_PROXIES`, the login limits under `APP_` or `SESSION_`): no new class, but an operator finds the limits in three places. Score 5.
34. **How the rate-limit pieces reach the web app.** **Decided: (a)**, by the human maintainer, 2026-11-27. (a) `RateLimitSettings` arrives the way every other settings class does: a `rate_limit_settings` parameter on the original author's `make_app`, loaded and put into the container's context, like `organization_settings`. Every binding (the clock, the key hasher, the Postgres store, `RateLimiter`, `LoginRateLimits` and `RateLimitedLogIn`) lives in one new `RateLimitProvider` (`src/app/base/main/ioc/rate_limits.py`), listed in `get_providers` with one line; the CLI (1e) reuses its shared part, `RateLimitProvider`, as Decision 35 split it; the public API needs none of it, because the request limits run in front of it (Decision 37). The 429 answer is one rule, `HTTP_429_TOO_MANY_REQUESTS_RULE`, beside the 503 rule (`src/app/base/inbound/http/errors/rules.py`). Score 8. (b) The provider loads its own settings, `make_app` untouched: the only settings class that bypasses `make_app`, and tests can't hand it in. Score 6. (c) Append the bindings to `CoreProvider` and `AuthProvider`: no new file, but the bindings scatter through two original classes and the CLI and public API copy them. Score 4. **What the code taught:** the import contracts refuse a route in `inbound` reading `main`'s settings, so `RateLimitProvider` hands the routes the one value they need, an `Ipv6PrefixLength` NewType defined beside `client_ip_bucket`, as `CookieName` hands them the cookie's name.
35. **How the CLI gets the rate limiter without the web app's login pieces.** **Decided: (a)**, by the human maintainer, 2026-11-30. SEC.D1.AT.J1.A1 refuses attempts past the limit "over HTTP and the CLI alike", in one count per username, so an attacker can't get 10 guesses over HTTP and 10 more through the CLI. Decision 34's provider couldn't be reused as it was: it also binds `RateLimitedLogIn`, which needs the web app's `LogIn`, and the CLI's container has no `LogIn`, so Dishka's check of the whole graph would refuse to build it. (a) Split the provider in `src/app/base/main/ioc/rate_limits.py`: `RateLimitProvider` keeps what every program shares (the clock, the key hasher, the Postgres store, `RateLimiter` and `LoginRateLimits`), and a new `WebRateLimitProvider` holds what only the web app uses (`RateLimitedLogIn` and `Ipv6PrefixLength`). `get_providers` lists both; `get_cli_providers` lists only the shared one, and `build_cli_container` passes `RateLimitSettings` into its context. Each program binds only what it can build (the public API needs no binding: Decision 37). Score 8. (b) Keep one provider and copy the shared bindings into `CliProvider`: written twice now and three times with the public API, and copies that drift would count differently. Score 5. (c) Give the CLI's container a stand-in `LogIn`, so the web provider builds there too: login pieces the CLI never uses, against `CliProvider`'s own docstring. Score 3. The CLI login attaches as Decision 31's login does: a wrapper, `RateLimitedCliIdentityProvider` (`src/app/base/main/cli/rate_limited_identity_provider.py`), around the unchanged `CliIdentityProvider`, bound as the CLI's `IdentityProvider` in `CliProvider` with one line.
36. **What sign-up does when the store holding the counts is down.** **Decided: (a)**, by the human maintainer, 2026-11-30. D1's research settled this for login (fails closed) and the general request limit (fails open), not for sign-up. While the counts live in Postgres it hardly matters, since sign-up can't save an account without Postgres either; it matters once Redis holds them (Step 1k) and can be down while Postgres is up. (a) Fail closed: the store's `StorageError` passes through `RateLimitedSignUp` before `SignUp` runs, and the sign-up route's existing rule answers 503. No extra code, and the same behaviour as login; during a Redis outage nobody can sign up, but no script can either. It is both reference libraries' default: django-ratelimit's `RATELIMIT_FAIL_OPEN` is `False` (https://github.com/jsocol/django-ratelimit/blob/e1130454337f4fd77c0cee98ff9e2d842388f85b/django_ratelimit/core.py#L250) and express-rate-limit's `passOnStoreError` is `false` (https://github.com/express-rate-limit/express-rate-limit/blob/f2fbded251a5c2186c244b612dabee970f5ad3c1/source/rate-limit.ts#L285). Score 8. (b) Fail open: the wrapper catches `StorageError`, logs a warning and lets the sign-up through; sign-ups keep working during an outage, but scripts are unlimited for that time, and it is a third behaviour to learn. Score 6.
37. **Where the request limits run, so the private app and `/public` are counted once.** **Decided: (a)**, by the human maintainer, 2026-12-01. The public API has its own container and is mounted inside the private app, so a limit put in each would count a `/public` request twice, or need the rate-limit bindings in both containers. (a) One middleware on the outer app in `make_app_with_public_api`, running just after `ProxyHeadersMiddleware`, so it sees the real caller: it covers the private app and `/public`, counts each request once, and gets the limiter from the web app's container, so the public API's container needs no rate-limit bindings (this replaces Decision 34's and 35's "the public API reuses `RateLimitProvider`"). The cost: the README's local `uvicorn ... make_app` command runs without request limits, as it runs without the production safety check (Decision 22). Score 8. (b) A middleware in each app: two places to configure, and `/public` counted twice unless one skips it. Score 5. (c) A dependency on every router: every route edited, and a router that forgets it is unlimited. Score 4.
38. **How the per-API-key limit tells keys apart.** **Decided: (a)**, by the human maintainer, 2026-12-01. SEC.D1.AT.J2.A4 limits one API key used from many IP addresses. (a) The middleware of Decision 37 counts the `X-API-Key` header's text, hashed like every other key (Decision 26), whether or not the key is real: about five lines in one file, no change to the public API, its container or its routes, and deleting them gives the original back. A made-up key gets a fresh count, but its requests are still counted per IP address. Score 8. (b) Count only proven keys, with a wrapper around `ApiKeyIdentityProvider`: a new class, rate-limit bindings in the public API's container, the 429 rule on every public route, and the request limits split across two places, to protect nothing the per-IP limit doesn't. Score 6.
39. **Which routes the request limits skip.** **Decided: (a)**, by the human maintainer, 2026-12-01. A Docker healthcheck, Kubernetes or a load balancer asks the probes every few seconds from one IP address, and reads a 429 as "the app is sick": it restarts a healthy app or stops sending it users, turning a flood into an outage. (a) Skip only the two probes, `/livez/` and `/healthz/`, a fixed list in the middleware; `/metrics`, `/docs` and `/openapi.json` stay counted, since anyone can reach `/metrics` until Step 3f protects it. Probes are never refused and don't write a count every few seconds; `/healthz/`'s one small database query goes unlimited, and nginx can keep the probes internal. Score 8. (b) Count every route: no list, but a probe can be refused, and each one writes to Postgres forever. Score 6. (c) Skip the probes and `/metrics`: a flood on `/metrics` goes uncounted before 3f, to spare Prometheus's 4 requests a minute. Score 5.
40. **What the 413 "body too large" answer looks like.** **Decided: (a)**, by the human maintainer, 2026-12-02. Starlette 1.7.0's `RequestBodyLimitMiddleware` does the refusing, but a throwaway probe showed its answer isn't the app's `{"code", "message"}` shape: plain text `Content Too Large` when the size is declared up front (on the private app and `/public` alike, and when the route never reads the body), and FastAPI's `{"detail": "Content Too Large"}` for a chunked body. (a) Starlette's middleware, wrapped by a small pure-ASGI translator in `src/app/base/inbound/http/` that swaps any 413 on its way out for `{"code": "HTTP_413_CONTENT_TOO_LARGE", "message": ...}`: Starlette still counts the real bytes; one error shape for every client; it matches the status code, never Starlette's text. Score 8. (b) Starlette's middleware as it is: one line, but two body shapes, both unlike every other error, and plan 18's frontend needs a special case. Score 6. (c) Our own body-limit middleware: full control, but about 60 lines re-doing what Starlette tests, the chunked case included, against the ground rule. Score 4. The limit is `RATE_LIMIT_MAX_BODY_BYTES` (1 MiB by default) in `RateLimitSettings` (Decision 33). It runs just after the request limits, so an attempt with a huge body is still counted. Nothing goes in `core`: body size is a transport rule, like nginx's `client_max_body_size`, with no business decision behind a port.
41. **Where the overload guard sits among the middlewares.** **Decided: (a)**, by the human maintainer, 2026-12-02. The request limits write to Postgres twice per request (4 times with an API key), so the guard's place decides whether an overloaded process still hits the database before turning work away. (a) First, just after `ProxyHeadersMiddleware` and before the request limits: a 503 costs one integer check and no database write, and the request limits' own work is part of what it caps, as load shedding is done in Envoy's overload manager and uvicorn's `--limit-concurrency`. While the process is full, a 503'd request isn't counted against its IP address; it is still refused, and counted again once there's room. Score 8. (b) After the request limits: every request counted, even a 503'd one, but each still makes its uncapped Postgres writes before it's shed, so the pile-up moves to the database connection pool. Score 5.
42. **Whether the health probes skip the overload guard.** **Decided: (a)**, by the human maintainer, 2026-12-02. A failed liveness probe gets the container restarted, dropping every request in flight; a failed readiness probe takes it out of the load balancer. (a) Both `/livez/` and `/healthz/` skip it, as they skip the request limits (Decision 39): a busy process isn't a sick one, and a probe costs almost nothing. The skip list moves into one shared module, `src/app/base/inbound/http/health/probes.py`, used by both middlewares. Score 8. (b) Only `/livez/` skips: a full process drains out of the load balancer, but in a flood every copy fills at once and the load balancer, with no healthy target, answers everyone with its own 502. Score 6. (c) Neither skips: a busy process is restarted mid-flood, and the overload cascades. Score 3.
43. **The `Retry-After` value on the overload 503.** **Decided: (a)**, by the human maintainer, 2026-12-02. A process is full only until a few requests finish, usually within a second for this API: too long a wait idles real users, too short brings polite clients straight back. (a) A fixed 1 second, the constant `RETRY_AFTER_SECONDS` in the middleware, the value Kubernetes' API server answers its own limit on requests in flight with; no setting to document or test. Score 8. (b) A setting, `RATE_LIMIT_OVERLOAD_RETRY_AFTER_S`, default 1: tunable without code, but one more setting almost nobody changes. Score 6. (c) A wait worked out from how busy the process is: often wrong, harder to test, and a load gauge an attacker can read. Score 3. The body is the app's existing 503, `SERVICE_UNAVAILABLE_MESSAGE`, the one the login gives when the rate-limit store is down.
44. **How the app talks to Redis.** **Decided: (a)**, by the human maintainer, 2026-12-03. redis-py was in the project only because `celery[redis]` brings it in, so a Celery upgrade could change or drop it. (a) redis-py's own async client, `redis.asyncio`, pinned directly as `redis==6.4.0` (the version already in `uv.lock`). Score 8. (b) Another async Redis client: a second library for one server. Score 4.
45. **How Redis starts when Celery is off.** **Decided: (a1)**, by the human maintainer, 2026-12-03. The `redis` service only started under the `celery` Compose profile, so `CELERY_ENABLED=false` with `RATE_LIMIT_STORE=redis` would leave every login answering 503. A profile is a label naming a reason to start services, not a container (`development` is on six services, none called "development"); a service's profiles are OR-matched. (a1) One profile per user of Redis, named after that user: `profiles: ["celery", "rate-limit-redis"]`, and `docker_env.sh` and `local_env.sh` add `rate-limit-redis` when `RATE_LIMIT_STORE=redis`. The Compose file itself answers "why is Redis running?", Compose does the OR, and a later cache adds `cache-redis`. There is still one `redis` service, used by every user, so a stack never runs two; the test stack's own Redis (`<project>-test`) is on purpose, like its own Postgres. Score 8. (a2) One derived `redis` profile, worked out in the scripts: the Compose line reads "Redis runs if Redis runs", and the reasons live only in two shell scripts. Score 6. (a3) A separate `REDIS_ENABLED` switch: a setting that can contradict the others (Redis off with Celery on), against the scripts' rule that profiles are derived, never set on their own. Score 4. (b) Redis always runs: a container nobody uses on most deployments, against `AGENTS.md` 4.1. Score 5. (c) The Redis store requires Celery: two unrelated switches tied together. Score 3.
46. **Where the counts live on the shared Redis.** **Decided: (a)**, by the human maintainer, 2026-12-03. Celery uses box (logical database) 0 for its queue and 1 for its results. (a) Their own box, `REDIS_RATE_LIMIT_DB`, default 2: a `FLUSHDB` on one never touches the other, and Redis Commander shows them apart. Redis Cluster only has box 0, but Celery's results already need box 1, so this adds no new limit. Score 8. (b) Box 0 with a `rate_limit:` prefix: clearing a stuck Celery queue would reset every lock-out. Score 6. (c) Box 1, beside Celery's results. Score 3. The keys start `rate_limit:` whatever the box.
47. **Seeing the counts in Redis Commander.** **Decided: (a)**, by the human maintainer, 2026-12-03. Flower shows Celery's tasks and workers, never Redis's boxes; Redis Commander is the Redis browser, like Adminer for Postgres, and only started under `celery-development`. (a) A `rate-limits` entry for box 2 in its `REDIS_HOSTS` (`${REDIS_RATE_LIMIT_DB:-2}`), and the profile `rate-limit-redis-development`, which the scripts work out like `celery-development`, so it starts in development whenever any user of Redis is on. Score 8. (b) The entry only, still under Celery: with Celery off, the human checks fall back to `redis-cli`. Score 6. (c) Nothing: box 2 is invisible in the one Redis browser the template ships. Score 4. The keys show no IP address or email: they are hashed (Decision 26).
48. **How the counts are laid out in Redis, and kept atomic.** **Decided: (a)**, by the human maintainer, 2026-12-03. Redis runs one command at a time, but adding a hit, reading the previous window and setting the expiry is three commands, and a refund must read before it writes ("only if above 0"). (a) One hash per key, `rate_limit:<hashed key>`, one field per window start, changed by two small Lua scripts. Redis runs a script as if it were one command, so nothing can cut in between the read and the write: what our single `INSERT ... ON CONFLICT DO UPDATE` is to Postgres. MULTI/EXEC can't make a step depend on an earlier answer, and WATCH means retry loops. `add_hit` adds 1 to this window, reads the previous one, drops older fields and sets the expiry; `remove_hit` takes 1 off only above 0; `clear` is one `DEL`. Each hash expires two windows after its last hit (a relative `EXPIRE`): never earlier than the Postgres row, and it doesn't need the app's and Redis's clocks to agree. Score 8. (b) One string key per window with MULTI/EXEC: `clear` would have to `SCAN` box 2 on every successful login. Score 6. (c) (b) with `clear` taking the window: changes the core port to suit one store, against Decision 24. Score 4.
49. **Testing the Redis store.** **Decided: (a)**, by the human maintainer, 2026-12-03. Eight of the Postgres store's tests describe what any store must do. (a) They move into one shared file, run against both stores by a `store` fixture with `params=["postgres", "redis"]`; the Postgres-only tests stay in the Postgres file and the Redis-only ones go in a Redis file. One list of promises, checked against every store. Score 8. (b) A copy for Redis: two copies drift. Score 5. (c) `fakeredis`: tests an imitation, and needs more packages for Lua. Score 3.
50. **How the app picks its store, and where the Redis client lives.** **Decided: (a)**, by the human maintainer, 2026-12-03. (a) A plain `if` in `RateLimitProvider.provide_rate_limit_store` on `RATE_LIMIT_STORE`: `postgres` builds the Postgres store as before and never creates a Redis client; `redis` opens a `redis.asyncio.Redis` client on box `REDIS_RATE_LIMIT_DB` and closes it when the container closes (a provider that `yield`s, as dishka already closes the Postgres engine). The CLI gets the same choice, as it lists `RateLimitProvider` too. A client is tied to one box, so what a later cache shares is the server and the `REDIS_*` settings, not the client. Score 8. (b) dishka's conditional bindings (`when=`): a feature nothing else here uses, for a two-way switch. Score 6. (c) Two provider classes picked in the registries: every program's container assembly would change. Score 5.
51. **What the Redis store does when Redis is slow or gone.** **Decided: (a)**, by the human maintainer, 2026-12-03. redis-py 6.4.0 waits forever by default (`socket_timeout=None`) and retries a refused connection 3 times, waiting about 1, 2 and 4 seconds, so a hung Redis would hang every request, and a downed one would make each wait seconds before failing. (a) `RATE_LIMIT_REDIS_TIMEOUT_SECONDS`, default 1, for connecting and for each command, plus one immediate retry, which hides the dead pooled connections left after Redis restarts. Like nginx's `proxy_connect_timeout` and `proxy_read_timeout`. A healthy Redis answers in well under a millisecond. Score 8. (b) The same values hard-coded. Score 7. (c) redis-py's defaults. Score 2.
52. **How the session cookie gets its `__Host-` name.** **Decided: (a)**, by the human maintainer, 2026-12-04. A browser accepts a `__Host-` cookie only when it's `Secure`, and development runs on plain `http://localhost` with `COOKIE_SECURE=false`, where the test client's cookie jar, like a browser, never sends a `Secure` cookie. (a) The prefix follows `COOKIE_SECURE`: `true` names the cookie `__Host-` plus `COOKIE_NAME`, `false` keeps `COOKIE_NAME`. One function, `session_cookie_name` (`src/app/base/main/config/session_cookie.py`), used wherever the name is read; production already refuses `COOKIE_SECURE=false` (Decision 20), so production always gets `__Host-auth_token`, and it now also refuses a `COOKIE_PATH` other than `/`, which `__Host-` requires. Development, the tests and the earlier human checks don't change; the name differs between development and production. Score 8. (b) The operator sets `COOKIE_NAME=__Host-auth_token`, and production refuses a name without it: no naming code, one more thing every deployment must get right. Score 6. (c) `__Host-` and `Secure` everywhere, development included: relies on browsers treating `http://localhost` as secure (Safari historically didn't), and every logged-in integration test changes. Score 3. Log-out deletes the cookie with the same `Secure`, `HttpOnly` and `SameSite` flags, or a browser ignores the deletion of a `__Host-` cookie: three keyword arguments on the original author's `delete_cookie` call (`AGENTS.md` 3.1).
53. **How the app knows when a session started.** **Decided: (a)**, by the human maintainer, 2026-12-04. Nothing recorded the login time, so a session used often enough never ended. (a) A `created_at` column on `auth_sessions`, set once at login; a session is expired once `created_at` plus `SESSION_ABSOLUTE_TTL_MIN` has passed, and a refresh never pushes `expiration` past that deadline. Lowering the setting ends long-running sessions at once too, and the start time is a plain fact for D5's export and D6's records; Django and Rails keep a session's limits on the server the same way. Rows from before the migration get the moment it ran as their start. Score 8. (b) Store the deadline itself, worked out once at login: a simpler check, but a changed setting only affects new logins. Score 7. (c) Carry the login time in the signed cookie, with no migration: the server can't see or clean up sessions by it, and it changes the original author's `JwtProcessor`. Score 5.
54. **Building the CSRF check ourselves, or using `asgi-csrf`.** **Decided: (a)**, by the human maintainer, 2026-12-04. (a) Write it in this codebase, following OWASP's signed double-submit recipe and Django's CSRF middleware: a random value plus an HMAC tying it to the session (or to "anonymous" before login), signed with a key derived from the pepper under its own label (`csrf-v1`), compared in constant time. One middleware and one route, no new dependency, every line readable here. Score 8. (b) Pin `asgi-csrf`: the least code, but its token isn't tied to the session (OWASP's "minimal protection"), from a small project with one maintainer and little recent activity, guarding every write. Score 4. (c) Research other libraries first, such as `starlette-csrf`: Step 2c waits, and might find nothing better. Score 6.
55. **On/off switches for the protections.** **Decided: (a)**, by the human maintainer, 2026-12-04, asked for so a protection's behaviour can be compared with and without it, in a browser or with curl (see "Every protection has its own switch" under Working method). (a) One switch per protection, on by default, refused off in production, with a loader test, an `env.example` line and its own on and off tests; the one exception is the breached-password check, which a story lets an operator turn off in production. Any one protection can be ruled in or out on its own. Score 8. (b) One master switch for everything: you can't tell which protection caused what you see. Score 5. (c) A switch per protection, allowed off in production with a log warning: a misconfigured deployment runs unprotected; Decision 2 chose refusing over warning for this reason. Score 4.
56. **Where the CSRF check runs.** **Decided: (a)**, by the human maintainer, 2026-12-04. (a) In the cookie app, `make_app`, added right after the session cookie's middleware so it sits just outside it and sees the session cookie each response sets or deletes; `/public` is skipped by path, since API keys travel in a header browsers never add on their own. The test client behaves like a frontend: `follow_csrf_contract` (`tests/base/integration/with_infra/csrf.py`) fetches a token, sends it on every request, and takes the fresh one a login or log-out hands out. The whole suite runs with CSRF on, and the README's local `make_app` is protected too. Score 8. (b) On the outer entrypoint only, like the request limits: the `it_client` tests never pass through the check, and the local `make_app` runs unprotected. Score 6. (c) In the cookie app, with `it_client` pinning `CSRF_ENABLED=false`: most integration tests run with the protection off. Score 4. *What the code taught:* the first full run had 9 failures, all tests building their own client and writing without a token; each now follows the contract too.
57. **The CSRF contract's names, and how clients get the token.** **Decided: (a)**, by the human maintainer, 2026-12-07, on a revised question. First asked as a choice between frameworks' names (Angular and axios's `XSRF-TOKEN` and `X-XSRF-TOKEN`, recommended so a same-origin frontend needs no CSRF code, scored 8; Django's, 7; names as settings, 6). The human maintainer asked why the backend should care what a frontend framework calls the cookie, since a client can set any header, then set the ground rule: "The back end is the single source of truth and dictates what the front end sends. Not the other way round". Re-asked: (a) names that match this codebase, the cookie `csrf_token` (`__Host-csrf_token` when `COOKIE_SECURE=true`), a pair with `auth_token`, sent back in the `X-CSRF-Token` header, plus the token route `GET /api/v1/account/csrf-token/`, which answers `{"csrf_token": "..."}` and sets the cookie; a response that logs in or out sends the fresh token in its own `X-CSRF-Token` header. One documented contract for every client. Score 8. (b) Django's names (`csrftoken`, `X-CSRFToken`): familiar to Django users, but unlike the rest of this codebase's naming. Score 6. *What the code taught:* since clients get the token from the route and the login's header, never from the cookie, the cookie is `HttpOnly`.
58. **How Swagger UI sends the CSRF token, and where the OpenAPI document declares it.** **Decided: (a), then (a)**, by the human maintainer, 2026-12-07, in two questions. Swagger UI sends only what the OpenAPI document declares, so without the header every write tried in it got 403. First: (a) declare `X-CSRF-Token` as a security scheme on every POST, PUT, PATCH and DELETE, required together with the session cookie where a route needs it, so Swagger's Authorize dialog holds the token and client generators see it; two pastes per session (the token, then the login's fresh one). Score 8. (b) A custom docs page whose script fetches the token and follows rotations: replaces the original `/docs`, more code, the header still unpublished. Score 6. (c) Switch `CSRF_ENABLED=false` for Swagger: development unprotected exactly when writes are tried. Score 3. Then, because FastAPI's documented recipe (`app.openapi = my_function`) is refused by mypy ("Cannot assign to a method"): (a) our own small class, `CsrfDocumentedFastAPI` (`src/app/base/main/csrf.py`), whose `openapi()` adds the scheme each time FastAPI builds the document, and `make_app` builds the app from it, a one-word touch to the original author's code. Score 8. (b) Edit the stored document once at the end of `make_app`: FastAPI rebuilds the document whenever a route is added later, and the header would silently disappear. Score 4. (c) The documented recipe with a `type: ignore`: against the no-suppression rule. Score 2. The scheme is declared even with `CSRF_ENABLED=false`, as the token route still answers then.
59. **What the protections' switches are called.** **Decided: (a)**, by the human maintainer, 2026-12-07. The names are what developers type into `.env`, so renaming later breaks their setups. (a) Each switch next to its protection's other settings, ending in `_ENABLED` like `CSRF_ENABLED` and `CELERY_ENABLED`: `RATE_LIMIT_LOGIN_ENABLED`, `RATE_LIMIT_SIGNUP_ENABLED`, `RATE_LIMIT_REQUESTS_ENABLED`, `RATE_LIMIT_BODY_SIZE_ENABLED`, `RATE_LIMIT_OVERLOAD_GUARD_ENABLED`, `SESSION_ABSOLUTE_TTL_ENABLED`, and `SECURITY_HEADERS_ENABLED` in a new `SecurityHeadersSettings`. Whoever turns a limit off sees its numbers beside it. Score 8. (b) One `SECURITY_` group holding every switch: one place, but each switch far from what it controls, and `CSRF_ENABLED` the odd one out. Score 6. *How "off" works:* the login and sign-up limits' wrappers pass straight to the original code and count nothing (the CLI login follows `RATE_LIMIT_LOGIN_ENABLED` too); the four outer middlewares aren't added at all; the session timer gets no deadline. The CSRF middleware stays in place doing nothing, because its token route must keep answering.
60. **How an unknown username costs the same time as a wrong password.** **Decided: (a)**, by the human maintainer, 2026-12-07. Checking a password is slow on purpose (bcrypt, about a quarter of a second), and an unknown username returned before any check, so a script timing the answers could list every real username (SEC.D3.AT.J1.A3, A4). Either way two lines change in the original author's `LogIn`, the only place that knows the user wasn't found. (a) Hash the typed password once with the configured hasher and throw the result away, through a new `UserService.hash_password_for_timing`, as Django's login does for a user that doesn't exist (https://github.com/django/django/blob/9e2e5a31e2ef2e8673d3c2a38d2a391dbf42cf23/django/contrib/auth/__init__.py#L391-L399): nothing stored, and the cost always follows the real hasher's pepper and work factor. Score 8. (b) Verify against a dummy hash made once at start-up with the real hasher: about 250 ms more on every start and every test app, one more stored value. Score 7. (c) A fixed bcrypt hash written in the code: goes stale the day the work factor changes, and the gap quietly returns. Score 4.
61. **The public API's route that issues an API key.** **Decided: (a)**, by the human maintainer, 2026-12-07. `POST /public/v1/api-keys/` (plan 8) checks a username or email address and a password, so it's a login in all but name, but the threat model named only the HTTP and CLI logins: it had no per-username limit, checked the password rules only for real accounts, and skipped the password check for unknown ones (SEC.D1.T10, SEC.D3.T11). (a) Treat it as a login: the same rule order and password work as the CLI, and the same per-username and per-IP counts as the HTTP login, so a guess there uses up the same tries; OWASP's rule for any route that checks a password, and the parity the human maintainer asked for. Score 9. (b) Fix the message and the timing only, and accept the missing limit: only the per-IP request limit slows guessing there. Score 5. (c) Accept all three gaps. Score 3.
62. **Where the API-key route's rate limiter lives.** **Decided: (a)**, by the human maintainer, 2026-12-07. The wrapper needs `LoginRateLimits`, which lived in `outbound/` beside `RateLimitedLogIn`, while `IssueApiKey` lives in `core/commands/`, and the import contracts let only outer layers import inner ones. (a) Move `LoginRateLimits`, and the login's counting key as `login_count_key`, into `core/common/services/rate_limiter.py` beside `RateLimiter`, and put `RateLimitedIssueApiKey` in `core/commands/` beside `IssueApiKey`: the login rules are an application policy every way in shares, kept in one place. Score 8. (b) Put the wrapper in `outbound/` beside `RateLimitedLogIn`: nothing moves, but `outbound/auth_ctx/` is the cookie login's folder (`AGENTS.md` 4.9). Score 6. The composition root wasn't an option: the public API's route in `inbound/` can't import from `main/`.
63. **The limit tests that fail when a window starts mid-test.** **Decided: (a)**, by the human maintainer, 2026-12-07. Windows start at fixed clock times, and the previous one still counts, weighted and rounded down (Decision 23), so a test that makes 10 failures and expects the 11th refused fails if a window starts between them: `test_failed_http_logins_count_toward_the_cli_login` did, at 18:00:00. (a) One-day windows in every integration test that counts across several requests (`tests/base/integration/with_infra/one_day_windows.py`): a window starts only at midnight UTC, and the tests keep the real clock and store. Score 8. (b) A fixed clock in those tests: fully deterministic, but the CLI builds its own container, so it would need a seam in production wiring only for tests. Score 6. (c) Re-run a failure: red stops meaning broken. Score 2. *What the code taught:* the request limits' windows are fixed in `WebRateLimitProvider`, not settings, so the tests replace those rules (`OneDayRequestLimits`), and a unit test that counts nothing now pins the real minute and hour (`tests/base/unit/main/ioc/test_rate_limits.py`).
64. **When the public API's documentation pages are hidden.** **Decided by the human maintainer, 2026-12-07: never.** "the public app always show the docs page because its meant to be used as API documentation for users who want to use the API instead of the website UI." The options put were (a) the private app's rule for both, pages only in development, score 8, and (b) hidden in production only, score 6. So the public API's `/docs` and `/redoc` stay in every environment, as plan 8 built them, and SEC.D3.AT.J1.A5 hides only the private app's pages, outside development, as before plan 17.
65. **How `/metrics` answers only the monitoring system.** **Decided: (a)**, by the human maintainer, 2026-12-08. `/metrics` lists every route, its traffic and its unhandled errors by type, and anyone who could reach the app could read it. Behind nginx or a load balancer every request arrives from the proxy's internal address, so "only the internal network" would let everyone in. (a) A token, `METRICS_TOKEN`, sent as `Authorization: Bearer <token>`, which Prometheus supports in its scrape config (https://prometheus.io/docs/prometheus/latest/configuration/configuration/#scrape_config), compared in constant time; without it `/metrics` answers what a route that doesn't exist answers; empty means open, for the local Prometheus; production refuses an empty token. Score 8. (b) A separate, unpublished port: needs Prometheus's multi-process mode with several uvicorn workers. Score 6. (c) Hide `/metrics` outside development: production has no metrics. Score 5. (d) An address allow-list: a misconfigured proxy opens it with no visible sign. Score 4. *What the code taught:* production also refuses a token under 32 characters, the length the app already demands of `JWT_SECRET` and `PASSWORD_PEPPER`; the check is `MetricsTokenMiddleware` on the outer app, so the original author's `make_app` and metrics setup are untouched.
66. **How SEC.D3.AT.J2.A3 is proven.** **Decided: (a)**, by the human maintainer, 2026-12-08. Two attacks: a shell command built from client text (`os.system(f"convert {filename}")` with a filename such as `photo.png; rm -rf /`), and response splitting (client text copied into a header, where a line break starts a forged header such as a second `Set-Cookie`). Neither was possible: the app runs no shell command, ruff's flake8-bandit rules S602 to S607 refuse one in `make check`, and every header value is made by the server. But no test proved either, so the rules could be switched off and a route could start echoing client text into a header with every test still passing. (a) A unit test that pins the lint rules in `pyproject.toml`, and an integration test that sends a line break and a forged `Set-Cookie` everywhere a client can put text, through the real app. Score 8. (b) Our own `ast` scan of the source for shell calls, plus the same integration test: a second list of dangerous calls to keep in step with ruff's. Score 6. (c) Accept ruff and code review as proof: both gaps stay open. Score 4.
67. **Where sqlmap and ZAP's active scan attack, and how the data survives them.** **Decided** by the human maintainer, 2026-12-08: "I think seed data running in the local development database is perfect for this. We already have a seed script that is always expanding. There is a local environment variable that adds the seed data when ever the docker image is updated via make down and make upd. The sqlmap and ZAP should attack the local development database for pen testing, never the production/remote database". And: "Remember the seed script adds data to the database. The development process often involves seeding the db, running tests, removing db volmes, seeding again etc" (one word's spelling corrected for the spellchecker). So the attacking tools run against the local development stack only, with whatever session a check needs, writes included, and a check that may have changed data ends with `make down` and `make upd`: the same cycle development already uses, which starts a fresh database the seed script fills (`SEED_DB_WITH_TEST_DATA=true`). Why that works: `db_pg` has no named volume, so Postgres keeps its data in the anonymous volume its image declares (`/var/lib/postgresql`), and "Anonymous volumes are not removed by default. However, as they don’t have a stable name, they are not automatically mounted by a subsequent `up`" (https://docs.docker.com/reference/cli/docker/compose/down/, "Description"). The seed script alone couldn't repair the data, since it skips a seeded user or key that already exists (`scripts/seed_db.py`). The options put were: (a) only attacks that can't change data, unauthenticated or read-only, score 8; (b) snapshot the database, attack as an admin, restore, score 6; (c) attack as an admin, then re-seed, score 5. The human maintainer's answer is (c), with the reset being the existing `make down` and `make upd`. **The rule for every security tool**, set by the human maintainer the same day, which also settles where Decision 16's ZAP runs go: "pen testing tools that attack and change the database should only run against the local dev stack. Pen tests that onkly test hardening but do not modify the database or cause database integrity issues can run against all stacks (local, remote, dev, production)". So sqlmap and ZAP's active scan run against the local development stack only; ZAP's passive scan, oha's load against the limits, and testssl.sh, which change no data, may run against every stack, D7's production runs included.
68. **How the password-reset email goes out, and what its timing gives away.** **Decided: (b)**, by the human maintainer, 2026-12-09: "We should not worry about this. Remember we still have to launch and we are a small business. We cant worry about every vulnerability otherwise we will never launch". The problem: a reset request answers the same message whether or not the email has an account, but sending an email through a provider takes half a second or more, so if the request waits for it, an attacker timing the answers learns which addresses have accounts. With Celery on, the email goes through the outbox and the worker, so the request only writes one row; with `CELERY_ENABLED=false`, a background handler runs inline and the request waits for the provider. (a) Send it after the response with FastAPI's `BackgroundTasks`, in both Celery modes. Score 8. (b) Use the existing event path, as the welcome email does, and accept the timing gap when Celery is off. Score 5. (c) A new dispatch mode that runs one handler after the response. Score 6. So the reset email follows the welcome email's pattern, and SEC.D4.US.J1.A1's "about the same time" holds with Celery on; with Celery off the gap is an accepted risk. **The rule behind it, for the rest of the plan:** a security feature that costs more than it protects for a small business about to launch is brought to the human maintainer, who may deprioritise it; launching comes first.
69. **What's left of plan 17, weighed against what it costs a solo developer to maintain.** **Decided: (a), with two items kept**, by the human maintainer, 2026-12-09: "I agree with everything but lets keep and also build - 5d account deletion with the last-Owner choice, and 5b data export" (one word's spelling corrected for the spellchecker). The problem: about 25 steps were left, each adding code, settings and tests one person maintains for as long as the template lives, and some cost far more than they protect at a small business's size. (a) Accept the AI agent's keep, defer and shrink recommendations as a set: plan 17 roughly halves, and each deferred story stays greyed out with its date. Score 8. (b) Weigh each item as its own decision: about 15 questions before building resumes. Score 6. (c) Build plan 17 as written. Score 4. What it means, step by step:
    - **Kept:** 4b password reset with the "your password was changed" email (4h shrinks to that email), 5a, **5b export**, 5c, **5d deletion with the last-Owner choice**, 5g, 6f, 7a, 7c, and from 7d the CI hardening, the backups and the proxy requirements on the deployment wiki page.
    - **Deferred** (each story greyed out, "⏸ Deferred (2026-12-09, Decision 69)"): 4c email verification and the pending email change (SEC.D4.US.J2.A1); 4d the breached-password check (SEC.D4.US.J2.A2, SEC.D4.OP.J1.A1); 6d and 6e the admin record (SEC.D6.OP.J1.A1); and from 7d the optional nginx and certbot service (Decision 14), until the first real server exists, since its main check needs a real domain.
    - **Shrunk:** 5e keeps the privacy-notice URL setting and its public route, not the version each account signed up under (*then dropped entirely by Decision 81*); 5f's `retention purge` deletes ended sessions and old rate-limit counts only, the rest of the schedule waiting for the stories it serves; 5h becomes a wiki page with the s22(5) notice and the Regulator's portal, without a CLI command.
    - **The risks accepted until then:** someone can sign up with an address they don't own, and an API key they make keeps working after the real owner resets the password (SEC.D4.T3, T10; Decision 11 keeps keys alive on password events); a password from a breach list is allowed if it meets the composition rule (SEC.D4.T4); admin actions are traced only in the app's logs (SEC.D6.T3); and HTTPS comes from the host's own proxy (SEC.D7.T4).
70. **Who makes the password-reset token: the email handler, or the command.** **Decided: (c), accept the risk**, by the human maintainer, 2026-12-09. The design had the email handler make the token and save its hash, so no live token ever waits in `event_outbox`; that would have made Notifications, which stores nothing of its own, write to a base table. (a) The handler makes it, in Notifications, through base's ports. Score 8. (b) The handler makes it, in base, with base's own event subscriptions in the registry. Score 5. (c) The command makes the token and stores its hash; the event carries the token, and the email handler only sends it, like the welcome email. Score 2. **The risk accepted:** with `CELERY_ENABLED=true`, the token sits in plain text in its `event_outbox` row, which is kept after relaying by default (`CELERY_OUTBOX_RETAIN_AFTER_RELAY=true`), so anyone who can read the database (a leaked dump, a backup, a support person) can take over an account whose reset was asked for in the last 30 minutes and not yet used. What limits it: the token works once and expires after the *reset token lifetime*; an operator can set `CELERY_OUTBOX_RETAIN_AFTER_RELAY=false` so relayed rows are deleted. With Celery off, nothing goes in the outbox. OWASP's Forgot Password Cheat Sheet asks for tokens "Stored securely" and "Stored in a secure manner, as discussed in the Password Storage Cheat Sheet" (https://cheatsheetseries.owasp.org/cheatsheets/Forgot_Password_Cheat_Sheet.html); the `password_reset_tokens` table still stores only the hash, and the outbox copy is the accepted gap. In the OWASP Top 10:2025 it sits under A07 Authentication Failures, whose mapped weaknesses include CWE-640, "Weak Password Recovery Mechanism for Forgotten Password" (https://top10.owasp.org/2025/A07_2025-Authentication_Failures).
71. **Which password changes email the owner.** **Decided: (a)**, by the human maintainer, 2026-12-09. The problem: an attacker who learns a password can log in and change it, and the owner hears nothing until their own login fails. Every password change already ends all sessions, but nothing warns the owner. OWASP Top 10:2025, A07 Authentication Failures. (a) An email on all three ways a password changes (a reset, the user's own change, an admin setting it); the reset raises the event in its own transaction, and the two original-author commands get thin wrappers that raise it, as `RateLimitedLogIn` wraps the login, so his code isn't edited. Score 7. (b) Resets only. Score 6. (c) No email, the risk accepted. Score 4. What (a) costs: one event, one email and two wrappers. For a change or an admin set, the email is queued in a second transaction just after the password is saved, so a crash between the two can lose that one email: accepted, since the password change itself, and the logging out of every session, are already committed.
72. **How a user downloads their data (SEC.D5.US.J1.A1, POPIA s23).** **Decided** by the human maintainer, 2026-12-10, in four answers. First, the blueprint, replacing the plan's single `GET /api/v1/account/data/`: "why not have export routes for a users organisations data like invites, organisations they belong to. It can also be paginated to not overwhelm the server ... This will set the blueprint for user data exports by module (what ever domain modules are added to this repo by any operator). A user will not need to export their profile data since that is not rows and columns of data" (one word's spelling corrected for the spellchecker). So **each unit offers its user's data through its own export routes**, and base gathers nothing: no registry hook, and removing a module removes its exports. The options first put were a registry hook in base (score 8), assembling the export in `main` (5), and base's data only, the risk accepted (5). Second, the format: "Is the expirt not supposed to be csv data that is returned in a request response? THe front end or postman can then immediately get a download of csv data?" (kept as written). So **each export is a CSV file**, streamed one page of rows at a time, so a big export never sits whole in memory, and sent with `Content-Disposition: attachment`, so a browser or Postman saves it. Third, the background mode: "email attachment now and then the stored file once we have the S3 solution built out in later plans. Remember an environment variable should determine whether we use Celery or process synchronously. Its important to have the ability to switch". So **a setting chooses** (replaced by the fourth answer, where the request chooses, and by Decisions 73 and 75): the CSV comes back in the response, or the request answers at once and the CSV is emailed to the account's address as an attachment by a background handler, which runs on Celery when `CELERY_ENABLED=true` (inline otherwise, as every background handler does). The options put were (a) streamed only, the background mode deferred, score 8; (b) streamed plus an emailed background mode, score 5; (c) streamed plus stored files and links, which needs file storage (plan 12) first, score 4. A stored file with an expiring link replaces the attachment once file storage exists. Fourth, the same day: "also should be a streamed in the response. The request should have the option for streamed response, email or storage link" (one word's spelling corrected for the spellchecker). So **the request chooses its delivery**: streamed in the response, or emailed; the storage link joins as a third choice when file storage exists (plan 12), and isn't offered before then. **The risk accepted with the email mode** (POPIA s19): the CSV sits unencrypted in the user's mailbox and the email provider's systems, and providers cap attachments at about 10 to 25 MB.
73. **What decides whether an emailed export is built by the Celery worker or inside the request.** **Decided: (a)**, by the human maintainer, 2026-12-10. The emailed export's handler is a background handler like the welcome email's, so the existing `CELERY_ENABLED` switch decides: on, the worker builds and emails the CSV; off, it runs inline in the request, as every background handler does. (a) Follow `CELERY_ENABLED`: no new setting. Score 8. (b) A separate `DATA_EXPORT_IN_BACKGROUND` setting: exports could run inline while Celery is on, at the cost of a new setting, a new way to choose a handler's mode, and two switches that can disagree. Score 6. So step 5b-3, the setting, is dropped.
74. **Where the CSV helpers live.** **Decided** by the human maintainer, 2026-12-10: `src/app/base/core/common/csv_export.py` and `src/app/base/inbound/http/csv_download.py`. Step 5b-1 had put them in `src/app/shared/`, but the `shared-internals` import contract (plan 16, import rule 5) lets only base's `main/` import `shared`, and the unit order puts `shared` above base's `inbound`, so neither a module's route nor base's own could use them. `shared` holds implementations behind a port that base owns, bound by base's `main/` (plan 16, "What goes where"), like the SMTP and console email senders; the CSV helpers are plain functions a caller imports directly. The CSV writer goes in `core` because the emailed export's handler (Step 5b-5) needs it and `core` never imports `inbound`; in `core/common`, because the CQRS contracts let commands, queries and handlers all import `core/common`, while a handler in `core/common` may not import `core/queries` (so not beside pagination in `core/queries/query_support/`); and beside `sentinels.py` rather than in `services/`, which holds domain services wired with ports (`UserService`, `RateLimiter`). The download helper builds an HTTP response, so it goes in base's `inbound`, beside the error-aware router every module's routes already use. Options put: (a) move both into base, score 8; (b) a port in base with the CSV writer behind it in `shared`, score 6 (one implementation, flexibility nobody asked for); (c) loosen plan 16's rules so units import `shared`, score 5; (d) each unit writes its own CSV code, score 3 (a copy of the CSV-injection guard per unit, OWASP Top 10:2025 A05 Injection).
75. **How a request chooses its export's delivery.** **Decided: (a)**, by the human maintainer, 2026-12-10. The CSRF check covers POST, PUT, PATCH and DELETE only, so an emailing GET could be set off by any page a logged-in user visits (`<img src=".../export/?delivery=email">`), and browsers and proxies prefetch and retry GETs; the email goes only to the account's own address, but the request would act without the user's say (CSRF, OWASP Top 10:2025 A01 Broken Access Control, CWE-352). (a) Two routes per export: `GET .../export/` streams the CSV, `POST .../export/email/` answers 202 and emails it, behind the CSRF token; plan 12 adds `POST .../export/link/`. Score 8. (b) One POST with `{"delivery": "stream" | "email"}`: covered by CSRF, but a download a link can't fetch, and one route answering a file (200) or "on its way" (202). Score 6. (c) One GET with `?delivery=email`: open to the CSRF and prefetch problem. Score 4.
76. **Where the emailed export's handler lives, and how it reads.** **Decided: (a)**, by the human maintainer, 2026-12-10. The handler runs after the request, so it reads by the user id its event carries, not through `CurrentUserService`; and every event handler lives in `core/common/events/handlers/`, which the CQRS contract "common must not import queries" keeps from `OrganizationReader` in `core/queries/ports/`. (a) A `MembershipExportReader` port in Organizations' `core/common/ports/`, implemented by `SqlaOrganizationReader`, read by both the download's query and the handler, with the handler in Organizations' `core/common/events/handlers/` and Organizations' first `WEB_SUBSCRIPTIONS` and `WORKER_PROVIDERS`. Score 8. (b) The handler in `core/queries/`, the first outside the handlers folder. Score 7. (c) The handler in Notifications, reading through Organizations' `core/api.py`, tying every module's export to Notifications. Score 5. Not a security question: no OWASP category.
77. **Base's own exports (Step 5b-6).** **Decided: (a), defer and accept the risk**, by the human maintainer, 2026-12-10. Without the profile (Decision 72), base's rows are API keys (label, prefix, created, expires, revoked, use count, last used) and login sessions (created, expires; a session's `id` is its cookie's value, a live credential, so it could never be exported). An emailed export for base needs base to subscribe handlers of its own, which only units do today. (a) Defer: Organizations' export is the blueprint. Score 8. (b) Download routes only for base. Score 6. (c) Both deliveries, with a new way for base to subscribe handlers. Score 5. **The risk accepted** (POPIA s23, no OWASP category): sessions can't be exported, and the API key list (`GET /api-keys/` on the public API) needs one of the user's keys to call. Base gets its exports when Identity moves into a module of its own (plan 16), which can subscribe its handler as Organizations does.
78. **SEC.D5.US.J1.A1's acceptance criteria.** **Decided: (a)**, by the human maintainer, 2026-12-10. The criteria still asked for one JSON answer with everything (replaced by Decisions 72 to 77), for the export to say who sees the user's information and that they can ask for corrections (s23(2)), which a CSV file has no place for, and for each download to be logged, which the download and the email request didn't do with the user's id. (a) Rewrite the criteria to match what's built; move "who sees my information" and "I can ask for corrections" to the privacy-notice story SEC.D5.US.J2.A1, since what a person is told is notice content (POPIA s18 lists the recipients a notice names) and the operator writes it; and add the user id to the two log lines, test first. Score 8. (b) Keep the two in this story, in the email's body: the download couldn't say them, and the template would write legal wording every operator changes. Score 5. (c) Leave the criteria. Score 2.
79. **How deleting an account learns about a module's data (Step 5d).** **Decided: (a)**, by the human maintainer, 2026-12-11. Deleting an account is base's (base owns users), but the last-Owner rule, its 409 list and deleting those organizations are Organizations', and base may not import a module. A bare delete of the user row would cascade the memberships away and leave every organization whose only Owner it was with no Owner at all: nobody could manage, invite to or delete it, and its data would be held with nobody responsible (POPIA's accountability). (a) An `AccountDeletionParticipant` port in base with two steps, "anything blocking this deletion?" (Organizations answers with the user's last-Owner organizations, the 409's list) and "clean up before the row goes" (Organizations deletes those organizations when the user ticked the box), asked of every participant in the deletion's transaction; each unit lists its participants in its `main/module.py`, and base's `main/` collects them, as it collects event subscriptions; the same pattern as `EmailSender`, a contract base owns and others implement. Plan 12's documents and any module an operator adds join the same way. Score 8. (b) A sync event whose handlers refuse by raising an error: no registry change, but a refusal hidden in an exception, carrying the 409's list. Score 5. (c) The delete-account route in Organizations: removing the module would remove account deletion. Score 3. POPIA s14 and s24, no OWASP category.
80. **What account deletion builds now (Step 5d).** **Decided: the core only**, by the human maintainer, 2026-12-11: "For solo dev/small team, this is not practical to build now" (one word's spelling corrected for the spellchecker), then, asked which way he meant it, "Build the core only". So 5d builds: the password check (re-authentication for a destructive action, OWASP Top 10:2025 A07); deleting the user row, so the existing cascades remove sessions, API keys, memberships, invitations and reset tokens; the last-Owner 409 with its list and the "also delete them" box, through Decision 79's participants; deleting the outbox rows that name the user; and a confirmation email to the address the account had (Regulation 3.6). Records naming the user as creator or inviter already stay with the name cleared (Step 5a). **Accepted:** members of a deleted organization aren't emailed, as an ordinary organization delete emails nobody (ORG.D1.OM.J1.A3); no legal-hold store, since the template keeps nothing a law obliges it to keep (a fork that adds invoices adds its own); emails already sent stay in the provider's systems and the recipients' inboxes. **Deferred to Step 7d (backups):** re-applying deletions on a restore; until then a restored backup brings deleted accounts back, and the operator deletes them again. The options put were (a) this core, score 8; (b) every criterion as written, with a deletion log outside the database, a replay script, a legal-hold area and an email to members, score 5; (c) the core without the confirmation email and the outbox clean-up, score 4. The other reading, deferring all of 5d (against Decision 69's keep), was offered and not chosen.
81. **No startup check for the privacy notice's address (Step 5e).** **Decided** by the human maintainer, 2026-12-11, rejecting the AI agent's suggestion that production refuse to start without `PRIVACY_NOTICE_URL`, as it does without `METRICS_TOKEN`: "This is just an issue of copy. Let common sense prevail. We don't need a logic check for this address. That is jusrt ridiculous. Why add code for an issue of copy?" (kept as written). The notice is the operator's published page and a link to it: content, not a control, so no code enforces it. The lesson for the rest of the plan: copy and content questions get no logic, checks or settings unless the human maintainer asks for them. Asked whether the setting and the route should go too, the human maintainer: "How is this even worth out time?" and "Code is a liability" (kept as written). So **Step 5e is dropped**: no setting, no route; SEC.D5.US.J2.A1 becomes copy on plan 18's sign-up page, a "Privacy Policy" link to the operator's published notice. This replaces Decision 17's "built in plan 17, backend only".
82. **How production logs are protected (Step 5g).** **Decided: (a)**, by the human maintainer, 2026-12-17. The problem: production logs are the `app` and `worker` containers' output, and Docker keeps it with no limit by default ("max-size ... Defaults to -1 (unlimited)", https://docs.docker.com/engine/logging/drivers/json-file/#options), so a year of usernames and email addresses (allowed in logs by Decision 18) stays for a year, against POPIA s14, and can fill the disk. Already in place: production refuses the console email sender, which would write reset links into the log (Decision 20), and no code logs a password or a token. Missing: any limit on what Docker keeps, and anything that stops a later log line from holding a secret. OWASP Top 10:2025, A09 Security Logging and Alerting Failures. (a) Docker's own log rotation on `app` and `worker` (`json-file`, a new file at 50 MB, the newest 10 kept, at most 500 MB each, https://docs.docker.com/reference/compose-file/container-spec/#logging), and "no secrets in logs" as a code-review rule, `AGENTS.md` 5.6: no application code. Score 8. (b) The same, plus a log filter that hides secret-looking values: a new class, its tests and a pattern list to keep up, which hides some harmless values and still misses some secrets. Score 5. No setting and no switch: the sizes are Docker configuration, read in one place, and turning rotation off protects nothing.
83. **Blocking `pip-audit` (Step 7a).** **Deferred**, by the human maintainer, 2026-12-17: "leave pip audit. Its not worth it at this moment. We have to ship". The problem: `make pip-audit`, run by the commit hook, lists known vulnerabilities but never fails (its `|| echo` turns every finding, and every network failure, into a warning), and CI never runs it, so a vulnerable dependency can be merged and deployed without anyone deciding to. On 2026-12-17 it reported 62 findings in 8 packages, all indirect: certifi, filelock, msgpack, opentelemetry-api, setuptools, soupsieve, virtualenv and wcmatch, mostly through the dev tools (pre-commit, pip-audit's own cache, the wiki's mkdocs plugins). OWASP Top 10:2025, A03 Software Supply Chain Failures. What was tried and put back: the eight raised to exact pins in `[tool.uv] constraint-dependencies` (`uv lock --dry-run` resolved them, with bracex, distlib and packaging following), and the script made blocking; the human maintainer asked whether it would block a commit (yes: every commit, including ones unrelated to dependencies, whenever a new finding is published), then deferred it. Both files are back as they were, so nothing waits on a `uv lock`. **The risk accepted:** known-vulnerable packages can be deployed; the warning still shows on every commit. When it's revisited, the pins above are the starting point, and the CI question (a step plus a weekly workflow, or neither) is still open.
84. **What Step 7c builds.** **Decided: (a), nothing new**, by the human maintainer, 2026-12-17. The problem: SEC.D7.OP.J1.A3 asked production to refuse empty or placeholder database, Redis and email passwords. Already refused, with tests: a short or placeholder `JWT_SECRET` or `PASSWORD_PEPPER`, `env.example`'s database password, and the console email sender (Step 0b, Decision 20). Left: an empty `REDIS_PASSWORD`, which Decision 20 already left out because a Redis password needs the Docker change Decision 13 deferred, and an empty `EMAIL_SMTP_PASSWORD`, which starts fine and fails at the first email, visible only in the worker's log. OWASP Top 10:2025, A02 Security Misconfiguration. (a) No new code: reword the criterion to match what's built, and accept the two. Score 8, given shipping comes first. (b) Refuse an empty email password in production when real email is on: one rule and its test, and it would also refuse an SMTP relay that needs no password. Score 6. Recorded with it: the original author's 32-character rule (`Field(min_length=32)` on both secrets in `settings.py`) has no test of its own; the story's 9 unit tests are the production check's.
85. **Backups (SEC.D7.OP.J2.A2).** **Decided** by the human maintainer, 2026-12-17: "I will backup by buying a package on the cloud. No need for code configuration." The template ships no backup or restore code: the operator buys a managed backup from their cloud provider (for example the provider's managed Postgres with its automatic backups, or a backup service for the server's disk), and that service's own restore is the restore. This replaces the D7 design's `pg_dump -Fc` scripts, their encryption, the 30 copies and the restore human check. What follows from it: how long backups are kept, where they're stored (inside or outside South Africa, POPIA s72) and who can restore them are the provider's settings, and the provider joins the outside services the operator signs a contract with (POPIA s21, the privacy wiki page's list); a restore brings back accounts deleted since that backup, so the operator deletes them again (Decision 80 had deferred re-applying deletions to this step; it stays a manual job).
86. **The rest of Step 7d: the proxy requirements, CI hardening and the port binding.** **Decided** by the human maintainer, 2026-12-17, after weighing each one's cost against its benefit. The proxy requirements: "Yes". A wiki section with no code. Without it, an operator who leaves the proxy out of `APP_TRUSTED_PROXIES` makes every caller look like the proxy, so one person's failed logins lock everyone out. CI hardening (SEC.D7.OP.J3.A2): "Make a note in the production readiness roadmap but not necessary for now. The current CI works well as a start. We have to ship remember" (one word's spelling corrected for the spellchecker: "readiness"). Deferred to the roadmap's "Also worth a look" list. **The risk accepted:** a moved tag on one of the three actions (GitHub's and Astral's) would run in CI with the repository's default token permissions. The workflow reads no secrets, and pull requests from forks already get a read-only token. OWASP Top 10:2025, A03 Software Supply Chain Failures. The port binding (SEC.D7.AT.J1.A1): "Seems like a cheap investment. Go ahead". A unit test that reads `docker-compose.yml`. Asked how the test would reach the file inside the Docker test image, the human maintainer chose to let the image see it through `.dockerignore`. The code then showed that no change was needed: the `app` service mounts the whole project at `/code` (`- .:/code`), so `make test-docker` reads the file too.
87. **Sent emails' outbox rows (SEC.D5.SY.J1.A1, SEC.D5.US.J1.A3).** **Decided: (a), a production setting with no code**, by the human maintainer, 2026-12-17. The problem: with Celery on, each email waits as a row in `event_outbox`, and `CELERY_OUTBOX_RETAIN_AFTER_RELAY` defaults to `true` (plan 4, so rows stay visible in Adminer). So every email's row is kept for ever once relayed: welcome, reset, invitation, export and account-deleted, each with its recipient's address. Account deletion (Step 5d) clears the rows still waiting that name the user, but not rows already relayed, nor its own confirmation email's row, queued after it. Personal information kept with no end date: POPIA s14 (retention). A privacy gap, like SEC.D5.T5, which no OWASP Top 10 category covers. (a) Production sets `CELERY_OUTBOX_RETAIN_AFTER_RELAY=false`, which the worker already honours by deleting each row once it is relayed (tested since plan 4): a line in the privacy wiki page's "Before you need it" list and its "How long data is kept" section, and a comment in `env.example`. Development keeps the rows. Score 8. (b) Add relayed rows older than N days to `retention purge`: about 10 lines and a setting, one TDD cycle; recent rows stay for debugging. Score 7. (c) Accept and write it down. Score 4. **The risk left:** an operator who skips the wiki page keeps the rows; nothing at startup refuses `true` in production (code, which this decision avoids).
88. **How many human checks, and which.** **Decided: (a), cut the duplicates and merge the near-duplicates**, by the human maintainer, 2026-12-17: "Security is important, I would be willing to do 44 checks if they truly required a human. I can do 24 checks even though 10 to 15 is ideal" (one word's spelling corrected for the spellchecker), then, on ZAP's active scan, "I dont like the idea of optional human checks. Its either something is important or its not." The problem: 44 checks, about 3.5 to 4 hours with about 10 stack restarts, against `AGENTS.md` 1.3's 5 to 15; about half repeated an integration test in the same way. Three reviews read every check against the tests that carry its stories, and against `AGENTS.md` 1.1 and 1.3.
    - **Kept:** what only a human can see: the real stack, Docker's and uvicorn's real settings, raw SQL read-back, real tools (oha, sqlmap, ZAP), a real client (Swagger UI), real emails in the worker's log, and the runbook's commands.
    - **Cut:** old checks 3, 4, 5, 7, 9, 13, 15, 16, 17, 18, 21, 23, 24 and 33.
    - **Merged:** 11 into 12 (with a read-back of the new session), 20 with 25, 31 into 30, 35 with 36, 37 into 38, and 40 into 44. Checks 22, 32, 38 and 39 shrank.
    - **Required, not optional:** ZAP's active scan stays a required check, now check 12. It finds what nobody thought to test, and most of its time is waiting.
    - **The result:** 24 checks, numbered 1 to 24, about 1.5 to 2 hours plus the active scan, and two fewer stack restarts.
    - **Fixed on the way:**
      - check 9's `| head -5`, which made curl print an error;
      - check 24's Expect, which named one bash error line where there are two;
      - check 18's membership order;
      - shell variables carried between checks;
      - curl's `-b` and `-c` on the URL's line;
      - flags explained only in an earlier check;
      - loops folding several requests;
      - `logs/` created before ZAP writes to it;
      - a note on where `-p fast-api-clean-template` comes from.
    - **An exception to `AGENTS.md` 6.1** ("every story is covered by at least one human check"): ten stories are proven by their tests only, marked "Tests only (Decision 88)" in the stories file's Human checks column: SEC.D1.AT.J1.A3, SEC.D1.AT.J2.A1, A2 and A4, SEC.D1.AT.J3.A1, SEC.D2.AT.J1.A6, SEC.D3.AT.J1.A3, SEC.D3.AT.J2.A2 and A3, and SEC.D7.OP.J1.A3.
    - The options put: (a) this, score 8; (b) cut harder to about 15, dropping the active scan, the stored-data looks in D1 and D6, and the bcrypt and token-hash looks, score 7; (c) keep all 44 and fix only the bugs and formatting, score 4.
    - **Amended the same day:** the human maintainer, on the ten stories left with tests only: "Lets give them a human check to be safe, a simple and fast human check". So each got one, checks 25 to 34 in a "Quick checks" section after D7, sharing one setup and one restart. No exception to `AGENTS.md` 6.1 remains: 34 checks in all.
89. **Secrets in a settings error (SEC.D5.SY.J1.A2; OWASP A09:2025).** **Decided: (a), hide the values**, by the human maintainer, 2026-12-20. The problem, found by human check 34: a wrong or missing setting stops the app at start-up, and pydantic's error, which lands in the log, also printed the values. With `POSTGRES_DB` missing, it showed the real `POSTGRES_PASSWORD` next to it. (a) pydantic's own `hide_input_in_errors=True` on the config every settings class shares, so a setting added later is covered too; the error still names the setting and the reason, but no longer shows the value typed (https://docs.pydantic.dev/latest/api/config/#pydantic.config.ConfigDict.hide_input_in_errors), score 9; (b) accept the risk: after a failed start, treat the log as secret and change the password, score 4.

## Proposed changes

### Working method

- **RED/GREEN TDD for every piece of new code** (`AGENTS.md` 2.1); a story that was built before this plan gets tests that pass at once, with no RED possible, said plainly when written.
- **Each step names the stories it serves and their test markers** (`@pytest.mark.story("SEC....")`); the stories file's status columns are updated after each GREEN.
- **Commands:** RED `uv run pytest <file> -v` or `make test-docker-file path=<path>`; GREEN `make check`; the end of each step one full `make test-docker` (`AGENTS.md` 1.3).
- **New tables come from mappings,** then `make migration msg="..."`, never hand-written; trigger SQL lives in a source module (`AGENTS.md` 4.7).
- **The back end dictates what the front end sends, never the other way round** (the human maintainer, 2026-12-07: "The back end is the single source of truth and dictates what the front end sends. Not the other way round"). A contract a client must follow (a header's name, a route that hands out a value) is named to fit this codebase, published in the OpenAPI document, and every client (a frontend, curl, Swagger UI) follows it (Decisions 57 and 58).
- **The private and public APIs answer alike** (the human maintainer, 2026-12-07: "private and public API should have perfect parity in json responses for content, documents and error messages. If public vs private API json responses diverse, it makes it harder to diagnore issues"). An error, a document or a piece of content that both apps can send has one shape, built in one place, such as the 500 body (Step 3b) and the login limits' 429 (Step 3g).
- **Every protection has its own switch** (Decision 55; the human maintainer, 2026-12-04: "we should make sure that its easy switch security settings on and off, maybe even via environment variable so that we can test browser and other behaviour with setting off vs test procections with the settings on. This goes for every domain in the security user stories"; one word's spelling corrected for the spellchecker). One `<GROUP>_<PROTECTION>_ENABLED` setting per protection, next to its other settings (Decision 59), on by default, with a loader test, an `env.example` line, a test with it off, and a production refusal (`production_safety.py`). The one exception is the breached-password check, whose switch production allows off (SEC.D4.OP.J1.A1, Decision 7).

### Steps

Each step: tests first, then production files. Cycle counts are rough (15 minutes each), plus about 3 to 4 hours per domain for its human checks, its `make test-docker` runs and its commit.

**Step 0. Shared groundwork** (about 6 cycles)
- 0a. `APP_TRUSTED_PROXIES` with its loader test; the app factory wraps the app in `ProxyHeadersMiddleware`; `docker-entrypoint.sh` adds `--no-proxy-headers`. Tests: integration, a forged `X-Forwarded-For` from an untrusted peer changes nothing; from a trusted one, the right-most untrusted address wins.
- 0b. The production safety check, starting with the settings that already exist (`COOKIE_SECURE`, `COOKIE_HTTPONLY`, `APP_DEBUG_MODE`, placeholder secrets). Tests: unit, one per refused setting.

**Step 1. D1 Abuse limits** (about 16 cycles)
- 1a. IP bucketing (IPv4, IPv4-mapped IPv6, IPv6 prefix) as a pure function. Unit. Built in `src/app/base/inbound/http/client_ip_bucket.py`; anything that isn't an IP address shares one `unknown` bucket (Decision 29).
- 1b. The `RateLimitStore` and `UtcClock` ports and the `RateLimiter` service with the sliding-window arithmetic, tested against an in-memory fake (Decisions 23 to 25). Unit.
- 1c. The keyed hash (Decision 26); the Postgres store, its `RateLimitBucket` class, mapping and migration (Decisions 27, 28). Integration (`with_infra`), including ten hits at the same moment. The two tests that pin the mapped tables list the new table.
- 1d. Login limits per username and per IP (HTTP), 429 with a fixed `Retry-After`, same for unknown usernames, success clears the username bucket, store failure answers 503. SEC.D1.AT.J1.A1, A2. **Done, 2026-11-27** (Decisions 30 to 34): `RateLimitSettings`; `RateLimitedLogIn` around `LogIn`; `RateLimitProvider`; the 429 rule with `Retry-After`; the Postgres store raises `StorageError` on any database failure, so login answers 503 and fails closed (item 7 of D1's research changes above). Tests: `tests/base/unit/outbound/auth_ctx/handlers/test_rate_limited_log_in.py`, `tests/base/integration/with_infra/account/test_log_in_rate_limits.py` (with an unreachable Postgres from `tests/base/integration/with_infra/unreachable_postgres.py`), the fail-closed tests in `tests/base/integration/with_infra/outbound/adapters/test_sqla_rate_limit_store.py`, and three loader tests in `tests/base/unit/main/config/test_loader.py`. The two characterisation tests that copy `make_app`'s settings gained `RateLimitSettings`, and the cookie app's OpenAPI snapshot gained the login route's `429`. `make test-docker`: 1143 passed, 12 skipped.
- 1e. CLI login per-username limit. SEC.D1.AT.J1.A1. **Done, 2026-11-30** (Decision 35): `RateLimitProvider` split into a shared part and `WebRateLimitProvider`; `RateLimitedCliIdentityProvider` around `CliIdentityProvider` counts every CLI login against the same per-username count as HTTP, refuses before any password check, clears the count on success, and fails closed when the store is down (the CLI's error handler prints it and exits 1). Tests: `tests/base/unit/main/cli/test_rate_limited_identity_provider.py` and `tests/base/integration/with_infra/cli/test_cli_log_in_rate_limits.py` (including failed HTTP logins that block the CLI). The characterisation test's pinned `cli → IdentityProvider` row now names `RateLimitedCliIdentityProvider`, and the CLI context there gained `RateLimitSettings`. `make test-docker`: 1149 passed, 12 skipped.
- 1f. Sign-up limit. SEC.D1.AT.J1.A3. **Done, 2026-11-30** (Decision 36): `RATE_LIMIT_SIGNUP_PER_IP` (10) and `RATE_LIMIT_SIGNUP_WINDOW_S` (3600); `RateLimitedSignUp` around the unchanged `SignUp` counts every attempt per IP address, "username taken" included, refuses with 429 and a fixed `Retry-After` before `SignUp` runs, never gives a hit back, and fails closed (503) when the store is down. `SignUpRateLimits` is built in `RateLimitProvider`, the wrapper in `WebRateLimitProvider`. Tests: `tests/base/unit/outbound/auth_ctx/handlers/test_rate_limited_sign_up.py`, `tests/base/integration/with_infra/account/test_sign_up_rate_limits.py`, and the three rate-limit loader tests in `tests/base/unit/main/config/test_loader.py`, which now cover the sign-up settings too. The cookie app's OpenAPI snapshot gained the sign-up route's `429`, and the "store is down" stand-in moved into the shared unit stubs (`RateLimitStoreThatIsDown`). `make test-docker`: 1159 passed, 12 skipped.
- 1g. Request limits per IP and per API key (middleware). SEC.D1.AT.J2.A1, SEC.D1.AT.J2.A4. **Done, 2026-12-01** (Decisions 37 to 39): `RATE_LIMIT_REQUESTS_PER_IP_PER_MINUTE` (300), `RATE_LIMIT_REQUESTS_PER_IP_PER_HOUR` (5000), `RATE_LIMIT_REQUESTS_PER_KEY_PER_MINUTE` (300) and `RATE_LIMIT_REQUESTS_PER_KEY_PER_HOUR` (5000). `RequestLimitsMiddleware` (`src/app/base/inbound/http/request_limits_middleware.py`) runs on the outer app in `make_app_with_public_api`, just after `ProxyHeadersMiddleware`: it counts every request but `/livez/` and `/healthz/` per IP address, and per `X-API-Key` header text when one is sent, refuses with the same 429 body as the login and sign-up limits and the longer window's `Retry-After`, and fails open with a warning when the store is down. Its rules, `RequestRateLimits`, are built in `WebRateLimitProvider`. The login and sign-up routes and the middleware now share `request_client_ip_bucket`, and the integration tests' "store is down" provider moved into `tests/base/integration/with_infra/unreachable_postgres.py` (`RateLimitStoreIsDown`). The cost, on the Postgres store: each request makes 2 writes before it runs, 4 with an API key, which is why the Redis store (1k) comes next in priority. Tests: `tests/base/unit/inbound/http/test_request_limits_middleware.py`, `tests/base/integration/with_infra/main/test_request_limits.py`, two more in `tests/base/unit/inbound/http/test_client_ip_bucket.py`, and the rate-limit loader tests in `tests/base/unit/main/config/test_loader.py`, which now cover the request settings too. `make test-docker`: 1181 passed, 12 skipped.
- 1h. Body size limit (Starlette's middleware, 413 in the app's JSON shape). SEC.D1.AT.J2.A2. **Done, 2026-12-02** (Decision 40): `RATE_LIMIT_MAX_BODY_BYTES` (1048576, 1 MiB). `BodySizeLimitMiddleware` (`src/app/base/inbound/http/body_size_limit_middleware.py`) wraps Starlette's own `RequestBodyLimitMiddleware`, which does the refusing (on the `Content-Length` header first, then by counting the bytes as they arrive, so a chunked body is caught too), and swaps any 413 on its way out for `{"code": "HTTP_413_CONTENT_TOO_LARGE", "message": "Request body is too large."}`. It's added in `make_app_with_public_api` just before `RequestLimitsMiddleware`, so it runs just after it and a request refused for its size is still counted; it covers the private app and `/public` alike. `make_app_with_public_api` now loads `RateLimitSettings` itself when the caller doesn't pass them, and hands the same object on to `make_app`, as it already did for `AppSettings`. Nothing in `core` changed. Tests: `tests/base/unit/inbound/http/test_body_size_limit_middleware.py`, `tests/base/integration/with_infra/main/test_body_size_limit.py`, and the rate-limit loader tests in `tests/base/unit/main/config/test_loader.py`, which now cover the new setting. `make test-docker`: 1191 passed, 12 skipped.
- 1i. Overload guard. SEC.D1.AT.J2.A3. **Done, 2026-12-02** (Decisions 5, 41 to 43): `RATE_LIMIT_MAX_REQUESTS_IN_FLIGHT` (100, per process). `OverloadGuardMiddleware` (`src/app/base/inbound/http/overload_guard_middleware.py`), a pure ASGI middleware like nginx's `limit_conn`, counts the requests its process is working on and answers a new one past the limit with 503 straight away, `Retry-After: 1` and the app's existing 503 body; a `finally` gives each place back however the request ends. It's added in `make_app_with_public_api` just before `ProxyHeadersMiddleware`, so it runs just after it and before the request limits, on the private app and `/public` alike. The health probes skip it; their list moved from `request_limits_middleware.py` into `src/app/base/inbound/http/health/probes.py` (`is_health_probe`), shared by both middlewares. Nothing in `core` changed. Tests: `tests/base/unit/inbound/http/test_overload_guard_middleware.py`, `tests/base/integration/with_infra/main/test_overload_guard.py` (a rate-limit store that waits for the test holds one request inside the request limits, proving Decision 41's order and that a 503 never reaches the store), and the rate-limit loader tests in `tests/base/unit/main/config/test_loader.py`, which now cover the new setting. `make test-docker`: 1202 passed, 12 skipped.
- 1j. Parameter pollution pinned by one test. SEC.D1.T6. **Done, 2026-12-02**: one integration test file, `tests/base/integration/with_infra/users/test_repeated_query_parameters.py`, on the real `GET /users/` as an admin. `?limit=0&limit=2` answers 200 with `limit` 2, and `?limit=2&limit=0` answers 422 naming `limit` with the input `"0"`: the last copy of a repeated parameter is both the one validated and the one the route uses. Built before plan 17, so its tests passed on their first run, with no RED possible. No unit test, as the research asked for one integration test, so the story keeps a red `0/0 (BU)`. `make test-docker`: 1204 passed, 12 skipped.
- 1k. Redis adapter, behind `RATE_LIMIT_STORE`, with Redis running independently of Celery. Integration. A priority: it establishes Redis as shared infrastructure for rate limits now and caching later. Decisions 44 to 51. **Done, 2026-12-03**: `RATE_LIMIT_STORE` (`postgres` by default, or `redis`), `RATE_LIMIT_REDIS_TIMEOUT_SECONDS` (1) and `REDIS_RATE_LIMIT_DB` (2). `RedisRateLimitStore` (`src/app/base/outbound/adapters/redis_rate_limit_store.py`) keeps one hash per key, `rate_limit:<hashed key>`, one field per window start in Unix seconds, changed by two Lua scripts run through redis-py's `register_script`; each hash keeps only this window and the previous one and expires two windows after its last hit; any `RedisError` becomes `StorageError`. `make_rate_limit_redis_client` (`src/app/base/main/ioc/rate_limits.py`) builds the client on box `REDIS_RATE_LIMIT_DB` with the timeout for connecting and for each command and one immediate retry; `provide_rate_limit_store` picks the store and closes the client when the container closes. The CLI's container now gets `RedisSettings` too, so the CLI login counts in the same store. `docker-compose.yml`: `redis` has `profiles: ["celery", "rate-limit-redis"]`, and `redis-commander` has `rate-limit-redis-development` and a `rate-limits` entry for box 2; `docker_env.sh` and `local_env.sh` add both profiles when `RATE_LIMIT_STORE=redis` (`docker compose config` showed `rate-limit-redis` alone starts `redis` without a worker). Nothing in `core` changed. Tests: `tests/base/integration/with_infra/outbound/adapters/test_rate_limit_store_contract.py` (eight store-neutral tests moved from `test_sqla_rate_limit_store.py`, run against both stores), `test_redis_rate_limit_store.py` beside it (the layout, the expiry, and a Redis that is down or hangs giving `StorageError` within the timeout), `tests/base/integration/with_infra/main/test_rate_limit_store_choice.py` (one wrong login's four counts land in the chosen store only, and the CLI follows the setting), the `it_rate_limit_redis` fixture (empties only box 2, behind the destructive-clean-up guard), and the loader tests. `make test-docker`: 1228 passed, 12 skipped. Still to do: D1's human check of Redis running with `CELERY_ENABLED=false`, and box 2 in Redis Commander. In TDD order:
  - 1k-1. The settings: `RATE_LIMIT_STORE` (`postgres` or `redis`, default `postgres`), `RATE_LIMIT_REDIS_TIMEOUT_SECONDS` (above 0, default 1) and `REDIS_RATE_LIMIT_DB` (0 or more, default 2), with loader tests and `env.example` lines.
  - 1k-2. The shared store tests: eight store-neutral tests move to `tests/base/integration/with_infra/outbound/adapters/test_rate_limit_store_contract.py` and run against both stores, with box 2 emptied before each test. RED on `[redis]`, then `RedisRateLimitStore` (`src/app/base/outbound/adapters/redis_rate_limit_store.py`) with its two Lua scripts.
  - 1k-3. The Redis-only tests: keys land in box 2 under `rate_limit:`, with an expiry; a Redis that is down, and one that never answers, both give `StorageError` within the timeout.
  - 1k-4. The wiring: the `if` in `provide_rate_limit_store` (Decision 50); an integration test that with `RATE_LIMIT_STORE=redis` a login lock-out's counts are in Redis, not in `rate_limit_buckets`.
  - 1k-5. Compose and the env scripts (Decisions 45 and 47): the `rate-limit-redis` profile on `redis`, `rate-limit-redis-development` and box 2 on `redis-commander`, and the matching lines in `docker_env.sh` and `local_env.sh`. Checked in D1's human checks, since no test runs Compose.

**Step 2. D2 Browser-facing** (about 10 cycles; built in the order 2d, 2e, 2a, 2b, 2c, 2f, 2g, with `make check` and the affected test folders after each GREEN, and full `make test-docker` runs at the end of 2c and of 2g)
- 2a. Cookie `__Host-` prefix and `Secure` deletion on log-out; production check for `COOKIE_SECURE` already in 0b. SEC.D2.AT.J1.A1, A4. **Done, 2026-12-04** (Decision 52): `session_cookie_name` and `csrf_cookie_name` (`src/app/base/main/config/session_cookie.py`) put `__Host-` in front of a cookie's name when `COOKIE_SECURE=true`; the cookie middleware, the routes' cookie scheme and the `CookieName` binding all use it. Log-out deletes the cookie with the same `Secure`, `HttpOnly` and `SameSite` flags. The production safety check also refuses a `COOKIE_PATH` other than `/`. `env.example` lists `COOKIE_SECURE=false`. Original-code touches (`AGENTS.md` 3.1): the `delete_cookie` call in `auth_cookie_middleware.py`, and the cookie name's one line each in `setup.py`, `run.py` and `ioc/outbound.py`. Tests: `tests/base/unit/main/config/test_session_cookie.py`, two in `test_production_safety.py`, and `tests/base/integration/with_infra/account/test_session_cookie.py` (the app built with `COOKIE_SECURE=true`, talked to over `https://`). `make test-docker-file path=tests/base/integration/with_infra/account/`: 51 passed; `make check`: 898 passed.
- 2b. Absolute session lifetime. SEC.D2.AT.J1.A6. **Done, 2026-12-04** (Decision 53): `SESSION_ABSOLUTE_TTL_MIN` (480). `auth_sessions` has a `created_at` column (migration `2026-12-04_121829_auth_sessions_created_at.py`, generated with `make migration`), set at login; `AuthSessionUtcTimer` treats a session as expired past `created_at` plus the lifetime, caps a refresh at that deadline, and stops refreshing a session already at it. Original-code touches: `AuthSession` gained `created_at`, the timer took the lifetime, and the session service sets `created_at` and uses the capped refresh. Tests: `tests/base/unit/outbound/auth_ctx/test_utc_timer.py`, three loader tests, and `tests/base/integration/with_infra/account/test_session_lifetime.py`, which passed on its first run, since the unit tests' GREEN had already built what it walks through. `make test-docker-file path="tests/base/integration/with_infra/account/ tests/base/integration/with_infra/users/"`: 124 passed; `make check`: 906 passed.
- 2c. CSRF tokens (signed double-submit cookie): issuing, checking, login and log-out rotation, `/public` exempt. SEC.D2.AT.J1.A2. About 5 cycles. **Done, 2026-12-07** (Decisions 54 to 57): `CSRF_ENABLED` (true). In `src/app/base/inbound/http/csrf/`: `CsrfTokenSigner` (a token is `<random>.<HMAC-SHA256>`, tied to `session:<session id>` or `anonymous`, with a key derived from the pepper under `csrf-v1`); `CsrfProtection`, the shared rules; `CsrfMiddleware`, which answers a POST, PUT, PATCH or DELETE without a matching, valid token with 403 `{"code": "HTTP_403_FORBIDDEN", "message": "Missing or invalid CSRF token."}`, skips `/public`, and hands out a fresh token (cookie and `X-CSRF-Token` header) on any response that starts or ends a session; and the token route `GET /api/v1/account/csrf-token/`. The session id is read from the session cookie with its signature checked but not its expiry, so a session that has just idled out gets the route's usual 401, not a 403. `src/app/base/main/csrf.py` wires them into `make_app`. Original-code touches: `make_app`'s `csrf_settings` parameter and its `setup_csrf(...)` line. Tests: `tests/base/unit/inbound/http/csrf/test_token_signer.py`, `test_csrf_middleware.py`, the loader and production-safety tests, and `tests/base/integration/with_infra/account/test_csrf.py`; the test helper `tests/base/integration/with_infra/csrf.py` (`follow_csrf_contract`) is used by `it_client` and by each test file that builds its own client. The cookie app's OpenAPI snapshot gained the route. The first full run: 9 failed, 1306 passed (clients writing without a token, Decision 56). `make test-docker`: 1315 passed, 12 skipped.
- 2d. Security headers middleware, docs pages exempted, HSTS production only. SEC.D2.AT.J1.A3. **Done, 2026-12-04**: `SecurityHeadersMiddleware` (`src/app/base/inbound/http/security_headers_middleware.py`), a pure ASGI middleware added last in `make_app_with_public_api`, so it wraps everything, the 413, 429 and 503 refusals included. It sets each header only if the response doesn't already have it. The docs pages (`/docs`, `/docs/oauth2-redirect`, `/redoc`, and the same under `/public`) get `frame-ancestors 'none'` as their only CSP; HSTS is sent only with `ENVIRONMENT=production`. `route_path` (`src/app/base/inbound/http/route_path.py`) now strips `ROOT_PATH` for both this and the health probes. Tests: `tests/base/unit/inbound/http/test_security_headers_middleware.py` and `tests/base/integration/with_infra/main/test_security_headers.py`. `make test-docker-file path=tests/base/integration/with_infra/main/`: 31 passed; `make check`: 894 passed.
- 2e. Tests for what already holds: `HttpOnly`, no CORS headers. SEC.D2.AT.J1.A4, A5. **Done, 2026-12-04**: built before plan 17, so these tests passed on their first run, with no RED possible. Tests: the `HttpOnly` test in `tests/base/integration/with_infra/account/test_session_cookie.py`, and `tests/base/integration/with_infra/main/test_no_cors.py` (no CORS header on a private route, a public one, or a preflight from another origin). No unit test of CORS, so SEC.D2.AT.J1.A5 keeps a red `0/0 (BU)`. `make test-docker-file path="tests/base/integration/with_infra/main/test_no_cors.py tests/base/integration/with_infra/account/test_session_cookie.py"`: 4 passed; `make check`: 894 passed.
- 2f. Swagger UI sends the CSRF token. SEC.D2.AT.J1.A2. **Done, 2026-12-07** (Decision 58): `declare_csrf_header` (`src/app/base/inbound/http/csrf/openapi.py`) adds a `CsrfToken` security scheme (`X-CSRF-Token`, in a header) to the OpenAPI document and lists it on every write, in the same requirement as the session cookie where a route needs one; `CsrfDocumentedFastAPI` (`src/app/base/main/csrf.py`) applies it each time FastAPI builds the document. Original-code touch: `make_app` builds the app from `CsrfDocumentedFastAPI` instead of `FastAPI`. Tests: `tests/base/unit/inbound/http/csrf/test_openapi.py` and `tests/base/unit/main/test_csrf.py`; the cookie app's OpenAPI snapshot gained the scheme on 21 writes. `make test-docker-file path=tests/base/integration/with_infra/account`: 62 passed; `make check`: 956 passed.
- 2g. A switch for every D1 and D2 protection. D1's stories and SEC.D2.AT.J1.A3, A6. **Done, 2026-12-07** (Decisions 55 and 59): `RATE_LIMIT_LOGIN_ENABLED`, `RATE_LIMIT_SIGNUP_ENABLED`, `RATE_LIMIT_REQUESTS_ENABLED`, `RATE_LIMIT_BODY_SIZE_ENABLED`, `RATE_LIMIT_OVERLOAD_GUARD_ENABLED`, `SESSION_ABSOLUTE_TTL_ENABLED` and `SECURITY_HEADERS_ENABLED` (new `SecurityHeadersSettings`), all true by default, each refused off by the production safety check and listed in `env.example`. `LoginRateLimits` and `SignUpRateLimits` gained `enabled`; `make_app_with_public_api` adds each outer middleware only when its switch is on, and takes `security_headers_settings` itself; the session timer accepts no lifetime. Tests: one with each switch off in the wrappers' and the timer's unit tests and in the four entrypoint test files under `tests/base/integration/with_infra/main/`, the loader tests, and one production refusal each. RED and GREEN: `make test-docker-file path=tests/base/integration/with_infra/main`: 13 failed, 25 passed, then 38 passed; `make check`: 975 passed. `make test-docker`: 1354 passed, 12 skipped, and the migration tests 11 passed.

**Step 3. D3 What errors and inputs reveal** (about 8 cycles)
- 3a. Delete the debug route; `DEBUG_MODE` refused in production (0b). SEC.D3.AT.J1.A1. **Done, 2026-12-07**: the folder `src/app/base/inbound/http/debug/` is deleted and `root_router.py` no longer includes it (a comment points to the development-only `/http_error/`); the cookie app's OpenAPI snapshot lost the path. Original-code touch: `root_router.py`. Test: `tests/base/integration/with_infra/main/test_debug_route.py` (`GET /debug/test-error/` answers 404). RED: `make test-docker-file path=tests/base/integration/with_infra/main/test_debug_route.py`, `assert 500 == 404`. GREEN: `make check`, 975 passed; `make test-docker-file path=tests/base/integration/with_infra/main/`, 39 passed.
- 3b. Pin both apps' 500 bodies. SEC.D3.AT.J1.A2. **Done, 2026-12-07**: the public API answered a crash with Starlette's plain text, and the outer catch-all then tried a second response, which a real server refuses and logs as a second traceback. `internal_server_error_response` (`src/app/base/inbound/http/errors/internal_server_error.py`) is now the one 500 response: `GlobalExceptionMiddleware` sends it, and `make_public_api_app` uses it as its catch-all handler, so both apps answer `{"code": "HTTP_500_INTERNAL_SERVER_ERROR", "message": "Internal server error"}` (the parity ground rule above). `GlobalExceptionMiddleware` notes when a response has started; if one has, it logs and alerts as usual and sends nothing more. Tests: `tests/base/unit/inbound/http/errors/test_exception_middleware.py` and `tests/base/integration/with_infra/main/test_server_errors.py`; two alerting tests in `test_metrics_and_alerting.py` gained the story's marker. RED: `uv run pytest tests/base/unit/inbound/http/errors/test_exception_middleware.py -v`, a second `http.response.start` sent; `make test-docker-file path=tests/base/integration/with_infra/main/test_server_errors.py`, a `JSONDecodeError` on the public API's plain text (the private app's JSON 500 and "logged once" passed at once, since only a real server refuses a second response). GREEN: `make check`, 977 passed; `make test-docker-file path="tests/base/integration/with_infra/main/ tests/base/integration/with_infra/observability/"`, 50 passed.
- 3c. CLI login: rules first, dummy hash. SEC.D3.AT.J1.A3. **Done, 2026-12-07** (Decision 60): `UserService.hash_password_for_timing` hashes the typed password once and throws the result away; `CliIdentityProvider` builds `RawPassword` before the lookup and calls it for an unknown username. Original-code touch: one method added to `UserService`. Tests: `tests/base/unit/core/common/services/test_user.py`, `tests/base/unit/main/cli/test_identity_provider.py` (the counting stand-in `CountingPasswordHasher` is in the shared unit stubs) and, written after GREEN, `tests/base/integration/with_infra/cli/test_cli_log_in_enumeration.py`; two CLI tests that used the rule-breaking `"irrelevant1"` now use a valid password. RED: `uv run pytest tests/base/unit/core/common/services/test_user.py tests/base/unit/main/cli/test_identity_provider.py -v`, an `AttributeError`, the rule message for a real username only, and `assert 0 == 1` for the password work. GREEN: the same command, 26 passed; `make check`, 980 passed; `make test-docker-file path=tests/base/integration/with_infra/cli/test_cli_log_in_enumeration.py`, 2 passed.
- 3d. HTTP login: dummy hash for unknown usernames. SEC.D3.AT.J1.A4. **Done, 2026-12-07** (Decision 60): `LogIn` calls `hash_password_for_timing` before its usual 401 for an unknown username. Original-code touch: those two lines in `LogIn`. Test: `tests/base/integration/with_infra/account/test_log_in_timing.py` (the whole app with a counting hasher: an unknown account and a wrong password, by username and by email, get the same 401 body for the same password work; an inactive account with a wrong password looks like an unknown one, which passed at once). RED: `make test-docker-file path=tests/base/integration/with_infra/account/test_log_in_timing.py`, `assert 0 == 1`. GREEN: `make test-docker-file path="tests/base/integration/with_infra/account/ tests/base/integration/with_infra/cli/"`, 97 passed and 1 failed: the window-boundary flake Decision 63 fixed, unrelated to this step (the CLI folder alone: 33 passed).
- 3e. Pin SQL injection and log injection behaviour. SEC.D3.AT.J2.A1, SEC.D3.T7. **Done, 2026-12-08**: built before plan 17, so these tests passed on their first run, with no RED possible. SQL injection: `tests/base/unit/inbound/http/users/test_list_users.py` (a sort field outside the list, the real column `password_hash` included, is refused), SQL text refused by `Username` (`test_username.py`), and `tests/base/integration/with_infra/users/test_sql_injection.py` (a sort field holding `DROP TABLE` gets 422 and the table still answers; SQL text in a description is stored and read back from Postgres character for character). Log injection: `tests/base/unit/main/config/test_logging_.py` (a line break in the message, an extra field or a traceback stays on one JSON line and reads back exactly), the line-break tests in `test_username.py`, `test_email.py` and `test_phone_number.py` (a phone number keeps only its digits, so a forged line after it is dropped, not refused), and a sign-up whose username holds a line break gets 400 and stores nothing (appended to the original author's `test_sign_up.py`). `make check`: 1009 passed; `make test-docker-file path="tests/base/integration/with_infra/users/test_sql_injection.py tests/base/integration/with_infra/account/test_sign_up.py"`: 8 passed.
- 3f. Hide `/docs` and `/redoc` of both apps in production; protect `/metrics`. SEC.D3.AT.J1.A5. **Done, 2026-12-08** (Decisions 64 and 65): the private docs pages were already hidden outside development, and the public API's stay by decision; plan 8's test in `tests/base/integration/with_infra/api_keys/test_public_docs_availability.py` gained the story, `/redoc` and the kept `/openapi.json` (no RED possible; `make test-docker-file path=tests/base/integration/with_infra/api_keys/test_public_docs_availability.py`: 5 passed). The metrics token: `METRICS_TOKEN` in a new `MetricsSettings` (empty by default, listed in `env.example`); `MetricsTokenMiddleware` (`src/app/base/inbound/http/metrics_token_middleware.py`), added first among the outer middlewares, so a script guessing tokens is still counted by the request limits; the production safety check refuses a token that is empty or under 32 characters. The protective middlewares moved unchanged into `_add_protective_middlewares` (`src/app/base/main/run_public_api.py`), because the new switch made `make_app_with_public_api` too complex for ruff. Three integration tests that used `/metrics` as "a route anyone may read" now use the CSRF token route. Tests: `tests/base/unit/inbound/http/test_metrics_token_middleware.py`, the loader and production-safety tests, and `tests/base/integration/with_infra/main/test_metrics_token.py`. RED: `uv run pytest tests/base/unit/inbound/http/test_metrics_token_middleware.py tests/base/unit/main/config/test_loader.py tests/base/unit/main/config/test_production_safety.py -q` and `make test-docker-file path=tests/base/integration/with_infra/main/test_metrics_token.py`, import errors. GREEN: `make check`, 1021 passed; `make test-docker-file path="tests/base/integration/with_infra/main/ tests/base/integration/with_infra/observability/"`, 53 passed.
- 3g. The public API's route that issues an API key gets the login's protections. SEC.D1.AT.J1.A1, A2, SEC.D3.AT.J1.A4. **Done, 2026-12-07** (Decisions 61 to 63): `IssueApiKey` checks the password rules before the lookup and calls `hash_password_for_timing` for an unknown account; `LoginRateLimits` and `login_count_key` moved into `core/common/services/rate_limiter.py` (a pure move, `make check` 980 passed before and after); `RateLimitedIssueApiKey` (`src/app/base/core/commands/rate_limited_issue_api_key.py`) counts every attempt per username and per IP address under the login's rules, refuses with 429 before any password check, and on success clears the username and refunds the IP hit; the route asks for it with the caller's IP bucket; the public container lists `RateLimitProvider` and a new `PublicApiRateLimitProvider`, and `make_public_api_app` takes the rate-limit and Redis settings, which `make_app_with_public_api` hands on. The public OpenAPI snapshot gained the route's 429. Flaky windows fixed (Decision 63): `tests/base/integration/with_infra/one_day_windows.py`, used by the login, sign-up, CLI, request-limit and store-choice tests. Tests: `tests/base/unit/core/commands/api_keys/test_issue_api_key.py`, `test_rate_limited_issue_api_key.py` beside it, `tests/base/integration/with_infra/api_keys/test_issue_api_key_rate_limits.py`, and `tests/base/unit/main/ioc/test_rate_limits.py`. RED: `uv run pytest tests/base/unit/core/commands/api_keys/test_issue_api_key.py -v` and `uv run pytest tests/base/unit/core/commands/api_keys/test_rate_limited_issue_api_key.py -v` (a missing module); `make test-docker-file path=tests/base/integration/with_infra/api_keys/test_issue_api_key_rate_limits.py`, `assert 201 == 429`. GREEN: `make check`, 988 passed; `make test-docker-file path="tests/base/integration/with_infra/api_keys/ tests/base/integration/with_infra/account/ tests/base/integration/with_infra/cli/ tests/base/integration/with_infra/main/"`, 192 passed, and 192 again after the one-day windows.
- End of Step 3: `make test-docker`, 1414 passed, 12 skipped, and the migration tests 11 passed (`logs/d3-test-docker.log`). Still open in D3 then: SEC.D3.AT.J2.A3 had no tests (Step 3h), and D3's human checks.
- 3h. Pin what stops shell commands and response splitting. SEC.D3.AT.J2.A3. **Done, 2026-12-08** (Decision 66): built before plan 17, so these tests passed on their first run, with no RED possible. `tests/base/unit/main/test_ruff_security_rules.py` reads `pyproject.toml` and fails if ruff's flake8-bandit rules (S602 to S607, in the `"S"` group) stop being selected, or if any part of `src/` is excused from them other than Alembic's generated migrations. `tests/base/integration/with_infra/main/test_header_injection.py` sends a line break and a forged `Set-Cookie` in the path, a query parameter, an `X-Forwarded-For` header, a login body and an `X-API-Key` header, through the real entrypoint, and checks that no response carries a header the attacker wrote or a line break in any header's value. `uv run pytest tests/base/unit/main/test_ruff_security_rules.py -v`: 3 passed; `make test-docker-file path=tests/base/integration/with_infra/main/test_header_injection.py`: 5 passed; `make check`: 1024 passed.

**Step 4. D4 Account recovery and trust** (about 23 cycles, with the second factor deferred)
- 4a. Token value object and hasher label. Unit. SEC.D4.US.J1.A1, SEC.D4.US.J2.A1. **Done, 2026-12-08**: `OneTimeToken` (`src/app/base/core/common/value_objects/one_time_token.py`) makes a fresh token from 32 random bytes (`secrets.token_urlsafe`, 43 URL-safe characters), refuses one sent back with any other shape ("This link is invalid or has expired."), and never shows its value when printed. `OneTimeTokenHasher` (`src/app/base/core/common/ports/one_time_token_hasher.py`, returning a `OneTimeTokenHash`) and `HmacSha256OneTimeTokenHasher` (`src/app/base/outbound/adapters/hmac_sha256_one_time_token_hasher.py`) store it as HMAC-SHA256 under the pepper's own sub-key, `one-time-token-v1`, following Decision 26's pattern, so no new decision was needed. Tests: `tests/base/unit/core/common/value_objects/test_one_time_token.py` and `tests/base/unit/outbound/adapters/test_hmac_sha256_one_time_token_hasher.py` (the three keyed hashers never match for the same text). RED: `uv run pytest tests/base/unit/core/common/value_objects/test_one_time_token.py tests/base/unit/outbound/adapters/test_hmac_sha256_one_time_token_hasher.py -q`, a missing module. GREEN: the same command, 14 passed; `make check`, 1045 passed. Nothing uses them yet (Step 4b wires them), so `make check` is the whole verification (`AGENTS.md` 1.3).
- 4b. Password reset: request, email (token made by the command and carried by the event, Decision 70), confirm, sessions ended (keys stay, Decision 11), notification email, clears the login count. SEC.D4.US.J1.A1. **Done, 2026-12-09** (the notification email is Step 4h's):
  - 4b-1. `RequestPasswordReset` (`src/app/base/core/commands/request_password_reset.py`), the `PasswordResetTokenStore` port, and `PasswordResetRequestedEvent` (the token never shown when printed). An unknown email or a deactivated account does nothing and raises nothing. Test: `tests/base/unit/core/commands/users/test_request_password_reset.py`. RED: `uv run pytest tests/base/unit/core/commands/users/test_request_password_reset.py -v`, a missing module. GREEN: the same command, 9 passed (10 once 4b-2 added the replacement test); `make check`, 1054 passed.
  - 4b-2. `ResetPassword` (`src/app/base/core/commands/reset_password.py`): the new password is checked before the token is used; every refused token gets "This link is invalid or has expired." (a `BusinessTypeError`, 400, the same words `OneTimeToken` uses for a wrong shape); the login counts for the username and the email are cleared before the commit; sessions end after it. Test: `tests/base/unit/core/commands/users/test_reset_password.py`, with the shared fakes in `tests/base/unit/core/commands/users/factories.py`. RED: `uv run pytest tests/base/unit/core/commands/users/test_reset_password.py tests/base/unit/core/commands/users/test_request_password_reset.py -v`, a missing module. GREEN: the same command, 20 passed; `make check`, 1065 passed.
  - 4b-3. The `password_reset_tokens` table (the account is the key, so one live token each; deleted with its account) and `SqlaPasswordResetTokenStore` (one `INSERT ... ON CONFLICT` to replace, one `DELETE ... RETURNING` to use up). Touches the original author's `mappings/all.py` with one call, as Step 1c did. Tests: `tests/base/integration/with_infra/outbound/adapters/test_sqla_password_reset_token_store.py`, and the two table lists (`tests/base/unit/outbound/persistence_sqla/mappings/test_all.py`, `tests/base/characterisation/outbound/persistence_sqla/mappings/test_mapped_tables.py`). RED: `uv run pytest tests/base/unit/outbound/persistence_sqla/mappings/test_all.py tests/base/characterisation/outbound/persistence_sqla/mappings/test_mapped_tables.py -v`, 2 failed (the table isn't mapped); `make test-docker-file path=tests/base/integration/with_infra/outbound/adapters/test_sqla_password_reset_token_store.py`, a missing module. GREEN: the two table lists pass; `make check`, 1065 passed; the human maintainer ran `make migration msg="add password_reset_tokens"` (revision `6954f6b7c593`, the stairway test 12 passed); then `make test-docker-file path=tests/base/integration/with_infra/outbound/adapters/test_sqla_password_reset_token_store.py`, 6 passed. (`make check`'s formatter later reflowed the generated migration's layout, nothing else.)
  - 4b-4. `PasswordResetSettings` (`PASSWORD_RESET_TOKEN_LIFETIME_MIN`, 1 to 1440, default 30; `PASSWORD_RESET_LINK_URL`, the frontend page the link opens, the token after `#`), with its loader tests in `tests/base/unit/main/config/test_loader.py` and `env.example` lines. A settings class of its own, so deleting the feature leaves `AppSettings` untouched. RED: `uv run pytest tests/base/unit/main/config/test_loader.py -v`, an import error. GREEN: the same command, 58 passed; `make check`, 1070 passed.
  - 4b-5. The command builds the whole link (`PasswordResetLinkUrl`, from `PASSWORD_RESET_LINK_URL`, then `#token=`), and the event carries `reset_link` instead of the bare token, so the email handler needs no settings in the web app or the worker. What the code taught: with the token in the event anyway (Decision 70), carrying the link costs nothing more and saves a settings binding in two containers. RED: `uv run pytest tests/base/unit/core/commands/users/test_request_password_reset.py -v`, an import error. GREEN: `uv run pytest tests/base/unit/core/commands/users/ -q`, 36 passed; `make check`, 1070 passed.
  - 4b-6. The routes, `POST /api/v1/account/password-reset/` (204 whether or not the email has an account) and `POST /api/v1/account/password-reset/confirm/` (204, or 400 "This link is invalid or has expired."), in `src/app/base/inbound/http/account/password_reset.py`; their wiring in a provider of its own, `PasswordResetProvider` (`src/app/base/main/ioc/password_reset.py`), listed in `provider_registry.py`; `make_app` takes `password_reset_settings`. Test: `tests/base/integration/with_infra/account/test_password_reset.py`. RED: `make test-docker-file path=tests/base/integration/with_infra/account/test_password_reset.py`, 8 failed (404, and no `OneTimeTokenHasher` bound). GREEN: the same command, 8 passed; `make check`, 1070 passed, after adding `PasswordResetSettings` to the web context in `tests/base/characterisation/main/test_container_bindings.py` and refreshing the OpenAPI snapshot with `uv run python -m tests.base.characterisation.main.test_openapi_snapshots` (only additions: the two routes and their two request bodies; the public API's document unchanged).
  - 4b-7. `SendPasswordResetEmail` in Notifications (background, like the welcome email; the link as a link and as text, and "If you didn't ask for this, you can ignore this email: nothing has changed"), bound for the web app and the worker, subscribed in the web app only. Its constants are named `RESET_EMAIL_...`: ruff's hard-coded-password check (S105) reads any constant named `PASSWORD_...` as a password. Tests: `tests/modules/notifications/unit/core/common/events/handlers/test_send_password_reset_email.py`, the handler lists in `tests/modules/notifications/unit/main/ioc/test_providers.py`, `tests/base/unit/main/test_modules.py` and `tests/base/characterisation/main/test_container_bindings.py`, and a journey test in `test_password_reset.py` (ask, the outbox row, the worker's own `_dispatch`, the emailed link, the new password logs in). RED: `uv run pytest tests/modules/notifications/unit tests/base/unit/main/test_modules.py tests/base/characterisation/main/test_container_bindings.py -q`, a missing module. GREEN: the same command, 171 passed; `make check`, 1076 passed; `make test-docker-file path=tests/base/integration/with_infra/account/test_password_reset.py`, 9 passed.
- 4c. ~~Email verification, the unverified allow-list, pending email change with a notice to the old address. SEC.D4.US.J2.A1.~~ Deferred (Decision 69).
- 4d. ~~Breached-password port, HIBP adapter, bundled list, the switch. SEC.D4.US.J2.A2, SEC.D4.OP.J1.A1.~~ Deferred (Decision 69).
- 4e. ~~TOTP: enrolment, the pending-second-factor step, recovery codes, turning it off, admin reset, CLI. SEC.D4.US.J2.A3, SEC.D4.US.J3.A1.~~ Deferred to a future plan (Decision 17).
- 4h. Security notification emails for password ~~and email~~ changes (the email-change notice is deferred with 4c, Decision 69). SEC.D4.SY.J1.A1. **Built, 2026-12-09** (Decision 71: all three ways a password changes):
  - 4h-1. `PasswordChangedEvent` (`src/app/base/core/common/events/password_changed.py`), raised by `ResetPassword`, staged before its commit. Tests: two more in `tests/base/unit/core/commands/users/test_reset_password.py`, and its call order. RED: `uv run pytest tests/base/unit/core/commands/users/test_reset_password.py -v`, a missing module. GREEN: the same command, 12 passed.
  - 4h-2. `SendPasswordChangedEmail` in Notifications (what changed and when, in UTC; "If this wasn't you, reset your password straight away"), bound for the web app, the CLI and the worker, and subscribed in the web app and the CLI (the CLI sets passwords too). Constants named `CHANGED_EMAIL_...` for ruff's S105. Tests: `tests/modules/notifications/unit/core/common/events/handlers/test_send_password_changed_email.py` and the handler lists. RED: `uv run pytest tests/modules/notifications/unit tests/base/unit/main/test_modules.py tests/base/characterisation/main/test_container_bindings.py -q`, a missing module. GREEN: the same command, 178 passed.
  - 4h-3. `NotifyingChangePassword` (`src/app/base/outbound/auth_ctx/handlers/notifying_change_password.py`), around the original author's `ChangePassword`, which is untouched: reads who is changing first (the original logs every session out last), runs the original, then stages, commits and dispatches the event in a transaction of its own. Test: `tests/base/unit/outbound/auth_ctx/handlers/test_notifying_change_password.py`. RED: `uv run pytest tests/base/unit/outbound/auth_ctx/handlers/test_notifying_change_password.py -v`, a missing module. GREEN: the same command, 3 passed.
  - 4h-4. `NotifyingSetUserPassword` (`src/app/base/core/commands/notifying_set_user_password.py`), around the original author's `SetUserPassword`: emails the account's owner, never the admin. Test: `tests/base/unit/core/commands/users/test_notifying_set_user_password.py`. RED: `uv run pytest tests/base/unit/core/commands/users/test_notifying_set_user_password.py -v`, a missing module. GREEN: the same command, 3 passed; `make check`, 1091 passed.
  - 4h-5. The wiring: `PasswordChangedEmailProvider` (`src/app/base/main/ioc/password_changed.py`) binds both wrappers for the web app, `CliProvider` binds the second; the change-password route, the admin set-password route and the CLI's `set-user-password` ask for the wrappers, one line each (touches to the original author's two route files and to the CLI command). Test: `tests/base/integration/with_infra/account/test_password_changed_email.py` (the owner's email waits in the outbox after a reset, his own change and an admin's; a refused change queues none). RED: `make test-docker-file path=tests/base/integration/with_infra/account/test_password_changed_email.py`, 2 failed (his own change and an admin's queued nothing; the reset and the refusal passed, since 4h-1 had built the first and the second pins what already held). GREEN: `make check`, 1094 passed (the OpenAPI snapshot unchanged); the same `make test-docker-file`, 4 passed. The CLI's email is proven by its binding and subscription only: the CLI tests run the command synchronously and can't read the outbox afterwards.
- 4f. Admin set-password ends sessions. New threat. SEC.D4.AT.J1.A2. **Done, 2026-12-08**: the original author's `SetUserPassword` takes an `AccessRevoker` and calls `remove_all_user_access` once the new password is committed, as his `DeactivateUser` already does. Both containers that offer the command bind a revoker that ends sessions only (`AuthSessionAccessRevoker` in the web app, `CliAccessRevoker` in the CLI); the public API, whose revoker removes API keys, doesn't offer it, so API keys stay (Decision 11). No new design was needed: the port and the pattern were the original author's. Original-code touch: `SetUserPassword`'s constructor and one call. Tests: `tests/base/unit/core/commands/users/test_set_user_password.py` (sessions end after the commit; a refused caller or an unknown user ends none) and, appended to the original author's `tests/base/integration/with_infra/users/test_set_user_password.py`, the target's own logged-in client gets 401 once an admin sets the password. RED: `uv run pytest tests/base/unit/core/commands/users/test_set_user_password.py -v`, a `TypeError` (no `access_revoker`); `make test-docker-file path=tests/base/integration/with_infra/users/test_set_user_password.py`, `assert 200 == 401`. GREEN: the unit tests, 3 passed; `make check`, 1031 passed; `make test-docker-file path="tests/base/integration/with_infra/users/ tests/base/integration/with_infra/cli/"`, 108 passed.
- 4g. Pin password storage. SEC.D4.AT.J1.A1. **Done, 2026-12-08**: built before plan 17, so these tests passed on their first run, with no RED possible. What the code taught: the original author's bcrypt tests in `tests/base/unit/outbound/test_bcrypt_password_hasher.py` are all marked `slow`, and `pyproject.toml`'s `addopts` (`-mnot(slow)`) leaves them out of every run, `make check` and `make test-docker` included: they are the "5 deselected" in every run's summary. So new tests in that file run at bcrypt's smallest work factor, 4, where a hash takes milliseconds: the stored hash is bcrypt at the configured work factor (`$2b$04$`, `$2b$05$`), and a hash checked without the pepper fails even for the right password. `tests/base/unit/main/config/test_settings.py` pins the default work factor, 11, and `tests/base/integration/with_infra/account/test_password_storage.py` signs up through the real route and reads Postgres's `password_hash`: `$2b$11$` and no password. `uv run pytest tests/base/unit/outbound/test_bcrypt_password_hasher.py tests/base/unit/main/config/test_settings.py -v`: 6 passed, 5 deselected; `make test-docker-file path=tests/base/integration/with_infra/account/test_password_storage.py`: 1 passed; `make check`: 1028 passed.

**Step 5. D5 Privacy and POPIA** (about 14 cycles)
- 5a. `SET NULL` on the two foreign keys (migration). SEC.D5.US.J1.A3. **Done, 2026-12-10:** `organizations.created_by_user_id` and `organization_memberships.invited_by_user_id` become nullable, `ON DELETE SET NULL`; the two entities' attributes become `UserId | None` (their constructors still ask for a real id: everything new has a creator or a sender); the invitations list joins the inviter with an outer join, so an invitation whose inviter was deleted is still listed, with `invited_by_username: null`. What the code taught: the inner join would have hidden such invitations from their invitee, so the field's API contract changes (string to string-or-null; the OpenAPI snapshot refreshed with `uv run python -m tests.base.characterisation.main.test_openapi_snapshots`, that one field the only difference). Test: `tests/modules/organizations/integration/with_infra/test_deleted_user_references.py`. RED: `make test-docker-file path=tests/modules/organizations/integration/with_infra/test_deleted_user_references.py`, 3 failed (`ForeignKeyViolation` on deleting the user). GREEN: `make check`, 1094 passed; the human maintainer ran `make migration msg="set null on organization creator and inviter"` (revision `0e20004ef406`, the stairway test 13 passed); then the same `make test-docker-file`, 3 passed. End of Step 4 and 5a: `make test-docker`, 1518 passed, 12 skipped, and the migration tests 13 passed (`logs/d4-5a-test-docker.log`). (A full `make test-docker` started at the end of Step 4 was killed by this RED run, which shared its Docker stack: two Docker test commands never run at once.)
- 5b. Export. SEC.D5.US.J1.A1. Redesigned by Decision 72: per-unit CSV exports, streamed in the response or emailed in the background, chosen by the request (Decision 72); `CELERY_ENABLED` decides where the emailed one is built (Decision 73). In TDD order:
  - 5b-1. A streaming CSV response, shared by every unit: rows in, a CSV download out, one page at a time. **Done, 2026-12-10:** `csv_text_chunks` and `csv_text` (`src/app/shared/core/csv_export.py`) write RFC 4180 CSV (CRLF line ends, double quotes only where needed), dates in ISO 8601, `None` as an empty cell, and put a `'` in front of any cell starting with `=`, `+`, `-`, `@`, a tab or a carriage return, so a spreadsheet never runs it as a formula (OWASP, CSV Injection: https://owasp.org/www-community/attacks/CSV_Injection). `csv_download_response` (`src/app/shared/inbound/http/csv_download.py`) streams the chunks as `text/csv; charset=utf-8` with `Content-Disposition: attachment`, and refuses a filename with anything but letters, digits, `.`, `-` and `_`. `shared` gains its first `core` and `inbound` folders, which its import contract already allows. Tests: `tests/shared/unit/core/test_csv_export.py` and `tests/shared/unit/inbound/http/test_csv_download.py`. RED: `uv run pytest tests/shared/unit/core/test_csv_export.py tests/shared/unit/inbound/http/test_csv_download.py -v`, missing modules. GREEN: the same command, 19 passed; `make check`, 1113 passed. **Moved the same day (Decision 74):** "which its import contract already allows" was wrong, because `shared-internals` lets only base's `main/` import `shared`. The writer is now `src/app/base/core/common/csv_export.py` and the response `src/app/base/inbound/http/csv_download.py`, unchanged but for their docstrings; their tests are `tests/base/unit/core/common/test_csv_export.py` and `tests/base/unit/inbound/http/test_csv_download.py`, and `shared`'s `core` and `inbound` folders are gone. RED: `uv run pytest tests/base/unit/core/common/test_csv_export.py tests/base/unit/inbound/http/test_csv_download.py -v`, both modules missing. GREEN: the same command, 19 passed; `make check`, 1118 passed, 13 contracts kept.
  - 5b-2. Organizations: my memberships and invitations as one CSV (one row per membership, accepted or pending), streamed in the response. **The query and the reader done, 2026-12-10:** `ExportMyMemberships` (`src/app/modules/organizations/core/queries/export_my_memberships.py`) checks the caller first, then hands back the rows one page of 500 at a time, until a short page, in the columns of `MEMBERSHIP_EXPORT_HEADER` (membership and organization ids, the organization's name, the role, the inviter's username, invited, accepted and expiry times). `OrganizationReader.list_memberships_for_export` and `SqlaOrganizationReader` read every row of the user's, accepted, pending or expired, oldest first, with the inviter outer-joined so a deleted inviter's row stays (Step 5a). Tests: `tests/modules/organizations/unit/core/queries/test_export_my_memberships.py` (5) and three in `tests/modules/organizations/integration/with_infra/test_sqla_organization_reader.py`. RED: `uv run pytest tests/modules/organizations/unit/core/queries/test_export_my_memberships.py -v`, a missing module; `make test-docker-file path=tests/modules/organizations/integration/with_infra/test_sqla_organization_reader.py`, 3 failed (no `list_memberships_for_export`), 10 passed. GREEN: `uv run pytest tests/modules/organizations/unit/core/queries/ -v`, 16 passed; `make check`, 1118 passed; the same `make test-docker-file`, 13 passed. The route waited for Decision 74 (where the CSV helpers live). **The route done, 2026-12-10:** `GET /api/v1/organizations/memberships/export/` (`src/app/modules/organizations/inbound/http/private_api/export_my_memberships.py`) streams the rows as `memberships.csv` through `csv_text_chunks` and `csv_download_response`; 401 and 403 come from the caller check before the download starts, and a database failure after it starts cuts the download short, since its 200 has been sent. `OrganizationsWebProvider` binds `ExportMyMemberships`; the public API doesn't, so a leaked API key can't pull a user's data (`AGENTS.md` 3.5), pinned in the bindings test's `ABSENT`. The cookie app's OpenAPI snapshot gains the route, with a `text/csv` 200 (diffed against a saved copy: that addition only). Tests: `tests/modules/organizations/integration/with_infra/test_membership_export.py` (3), the web binding in Organizations' `test_providers.py` and in `test_container_bindings.py`. RED: `uv run pytest tests/modules/organizations/unit/main/ioc/test_providers.py -q`, 1 failed (`NoFactoryError`); `make test-docker-file path=tests/modules/organizations/integration/with_infra/test_membership_export.py`, 3 failed (404). GREEN: `make check`, 1120 passed (after `uv run python -m tests.base.characterisation.main.test_openapi_snapshots`); the same `make test-docker-file`, 3 passed.
  - 5b-3. ~~The setting that switches to the background mode, with its loader test.~~ Dropped by Decision 73: `CELERY_ENABLED` decides.
  - 5b-4. Attachments on the `EmailSender` port and both its adapters. **Done, 2026-12-10:** `EmailAttachment` (filename, content as bytes, MIME type) beside the port in `src/app/base/core/common/ports/email_sender.py`, and `send()` takes `attachments=()`, so every existing caller is unchanged. `SmtpEmailSender` builds a `multipart/mixed` message with each file in base64 and its name in `Content-Disposition` (quoted by the email package), and the same `multipart/alternative` as before when there's none; both adapters log each attachment's name and size, never its contents (personal data doesn't go in logs). `SpyEmailSender` records attachments. The adapters had no tests of their own; now `tests/shared/unit/outbound/adapters/test_smtp_email_sender.py` (2, with `aiosmtplib.send` replaced by a stand-in that keeps the message) and `test_console_email_sender.py` (1). RED: `uv run pytest tests/shared/unit/outbound/adapters/ -v`, `EmailAttachment` missing. GREEN: the same command, 3 passed; `make check`, 1123 passed; `make test-docker-file path=tests/base/integration/with_infra/account`, 80 passed.
  - 5b-5. The background mode for Organizations' export: the route answers 202, an event takes the request to a handler that builds the CSV and emails it. **Done, 2026-12-10**, in three cycles:
    - **The read moves to `core/common` (Decision 76).** `MembershipExportReader` and `MembershipExportQm` (`src/app/modules/organizations/core/common/ports/membership_export_reader.py`) replace the method 5b-2 put on `OrganizationReader`; `SqlaOrganizationReader` implements both. The port takes plain `limit` and `offset`: `OffsetPaginationParams` lives in base's `core/queries/`, which the contract "common must not import queries" keeps from `core/common` (`lint-imports` caught it). The columns, the file name and the paging move to `src/app/modules/organizations/core/common/membership_export.py` (`membership_export_pages`), so the download and the email send the same file; `ExportMyMemberships` only checks the caller now. Tests: `tests/modules/organizations/unit/core/common/test_membership_export.py` (5, the paging tests moved from the query's), the query's own (2), `membership_export_factories.py` (test support), the reader's integration tests updated. RED: `uv run pytest tests/modules/organizations/unit/core/common/test_membership_export.py tests/modules/organizations/unit/core/queries/test_export_my_memberships.py tests/modules/organizations/unit/main/ioc/test_providers.py -q`, missing modules. GREEN: `make check`, 1126 passed; `make test-docker-file path=tests/modules/organizations/integration/with_infra`, 100 passed.
    - **The event, the command and the handler.** `MembershipExportRequestedEvent(user_id, email)`; `RequestMembershipExportEmail` (`core/commands/`) stages it, commits and dispatches, with the logged-in caller's own id and address; `EmailMembershipExport` (`core/common/events/handlers/`, background) reads the event's user's rows through the port, joins them with `csv_text` and sends `memberships.csv` as `text/csv` with `EmailSender`, the email saying what to do if it wasn't asked for. Tests: `test_membership_export_requested.py` (1, survives the outbox), `test_request_membership_export_email.py` (2), `test_email_membership_export.py` (3). RED: the three files, missing modules. GREEN: 6 passed; `make check`, 1132 passed.
    - **The route and the wiring.** `POST /api/v1/organizations/memberships/export/email/` (`inbound/http/private_api/request_membership_export_email.py`) answers 202 with no body, behind the CSRF token (Decision 75). Organizations gets its first `WEB_SUBSCRIPTIONS` (`MembershipExportRequestedEvent` → `EmailMembershipExport`) and its first `WORKER_PROVIDERS` (`OrganizationsWorkerProvider`: the handler and its read); the web provider binds the command and the handler (inline when Celery is off); the public API binds neither. The cookie app's OpenAPI snapshot gains the route (diffed: that addition only). Tests: four in `test_membership_export.py` (202 and an outbox row with nothing sent yet; the journey from asking, through the worker's `_dispatch`, to the attachment in the spy's inbox; a blank `X-CSRF-Token` refused with 403 and nothing queued; 401), the bindings and subscriptions in `test_container_bindings.py`, `test_modules.py` and Organizations' `test_providers.py` (with a worker case). The CSRF test passed at RED too: the CSRF check runs before routing, so a forged POST gets 403 even before the route exists. RED: `uv run pytest tests/modules/organizations/unit/main/ioc/test_providers.py tests/base/unit/main/test_modules.py -q`, `OrganizationsWorkerProvider` missing; `make test-docker-file path=tests/modules/organizations/integration/with_infra/test_membership_export.py`, 3 failed (404), 4 passed. GREEN: `make check`, 1138 passed (after `uv run python -m tests.base.characterisation.main.test_openapi_snapshots`); `make test-docker-file path=tests/modules/organizations/integration/with_infra`, 104 passed.
  - 5b-7. Each download and each emailed export logged with the user's id (SEC.D5.US.J1.A1 as rewritten by Decision 78). **Done, 2026-12-10:** `ExportMyMemberships` logs "downloading for user <id>" once the caller is known, and `RequestMembershipExportEmail` logs "done, for user <id>"; the id, never the email address. Tests: one more in each of `test_export_my_memberships.py` and `test_request_membership_export_email.py` (`caplog`). RED: `uv run pytest tests/modules/organizations/unit/core/queries/test_export_my_memberships.py tests/modules/organizations/unit/core/commands/test_request_membership_export_email.py -v`, 2 failed (no id in the log). GREEN: the same command, 6 passed; `make check`, 1140 passed.
  - 5b-6. ~~base's own exports (API keys, sessions), once the open question of how base subscribes its own handlers is settled.~~ Deferred by Decision 77, the gap accepted, until Identity becomes a module.
  - **End of Step 5b, 2026-12-10:** `make test-docker`, 1574 passed, 12 skipped, 5 deselected, in 26:00; migrations 13 passed (`logs/5b-test-docker.log`). The 16 "Unhandled exception" lines are the alerting tests', as before. Against the previous full run only SEC.D5.US.J1.A1's counts changed: 37/37 (BU), 10/10 (BI), copied into the stories file.
- 5c. Pin correction (profile editing). SEC.D5.US.J1.A2. **Done, 2026-12-10:** built before plan 17 (plan 10), so the tests already existed and pass at once, with no RED possible. The two files that prove a user changes their own username, email, phone number and description now name SEC.D5.US.J1.A2 beside USR.D2.US.J3.A2: `tests/base/unit/outbound/auth_ctx/handlers/test_update_own_profile.py` and `tests/base/integration/with_infra/account/test_update_own_profile.py`. `uv run pytest tests/base/unit/outbound/auth_ctx/handlers/test_update_own_profile.py -q`, 16 passed (16/16 BU); `make test-docker-file path=tests/base/integration/with_infra/account/test_update_own_profile.py`, 9 passed (9/9 BI); `make check`, 1140 passed. The stories file's count is copied at the next full run.
- 5d. Deletion, with the last-Owner choice and the confirmation email. SEC.D5.US.J1.A3. The core only (Decision 80), with modules joining through participants (Decision 79). In TDD order:
  - 5d-1. The use case. **Done, 2026-12-11:** `DeleteMyAccount` (`src/app/base/outbound/auth_ctx/handlers/delete_my_account.py`), beside the original author's `ChangePassword`, whose `AuthService` it uses to clear the cookie: the current password first (`ReAuthenticationError`, 403, as for a password change); then every participant's sole-owned items, refused with `SoleOwnedItemsError` (409, with the list) unless `delete_sole_owned`, otherwise each participant deletes them; then `AccountEraser.erase`; `AccountDeletedEvent` (id, username, email) staged after the erase, so the outbox clean-up can't take the confirmation's own row; commit; log the session out; dispatch. New ports: `AccountDeletionParticipant`, `SoleOwnedItem` and `AccountDeletionParticipants` (`src/app/base/core/common/ports/account_deletion_participant.py`) and `AccountEraser` (`src/app/base/core/commands/ports/account_eraser.py`, a port of its own so the original `UserTxStorage` stays as it was); the event in `src/app/base/core/common/events/account_deleted.py`. Test: `tests/base/unit/outbound/auth_ctx/handlers/test_delete_my_account.py` (5). RED: `uv run pytest tests/base/unit/outbound/auth_ctx/handlers/test_delete_my_account.py -v`, a missing module. GREEN: the same command, 5 passed; `make check`, 1145 passed.
  - 5d-2. The Postgres eraser. **Done, 2026-12-11:** `SqlaAccountEraser` (`src/app/base/outbound/adapters/sqla_account_eraser.py`) deletes every `event_outbox` row whose JSON payload holds the user's id or email address in double quotes (so `mj.peter.parker@...` is never taken for `peter.parker@...`; `autoescape` keeps a `_` in an address from acting as a wildcard), then the user's row through the session that loaded it; the database's `ON DELETE` rules do the rest. Test: `tests/base/integration/with_infra/outbound/adapters/test_sqla_account_eraser.py` (2). RED: `make test-docker-file path=tests/base/integration/with_infra/outbound/adapters/test_sqla_account_eraser.py`, a missing module. GREEN: the same command, 2 passed (after the test copied an id out before `expire_all()`, a test bug); `make check`, 1145 passed.
  - 5d-3. Organizations' participant. **Done, 2026-12-11:** `SqlaAccountDeletionParticipant` (`src/app/modules/organizations/outbound/adapters/sqla_account_deletion_participant.py`) lists, oldest first, the organizations the user is the last accepted, active Owner of (`count_owners`'s rule: a deactivated Owner or a pending invitation doesn't count, ORG.D3.OM.J3.A5), as `SoleOwnedItem(kind="organization", ...)`, and deletes exactly those in one statement, their memberships and invitations going by cascade. Test: `tests/modules/organizations/integration/with_infra/test_sqla_account_deletion_participant.py` (2). RED: `make test-docker-file path=tests/modules/organizations/integration/with_infra/test_sqla_account_deletion_participant.py`, a missing module. GREEN: the same command, 2 passed; `make check`, 1145 passed.
  - 5d-4. The registry and the wiring. **Done, 2026-12-11:** the registry's `Unit` gains `ACCOUNT_DELETION_PARTICIPANTS` (classes), combined by `collect_account_deletion_participants` in registration order (`src/app/base/main/modules.py`); Organizations lists `SqlaAccountDeletionParticipant` and binds it in `OrganizationsWebProvider`, shared and Notifications list none. `AccountDeletionProvider` (`src/app/base/main/ioc/account_deletion.py`, one line in `provider_registry.py`, so `CoreProvider` stays as it was) binds `SqlaAccountEraser` as `AccountEraser`, `DeleteMyAccount`, and builds `AccountDeletionParticipants` from the request's container, as `CoreProvider` builds the handler registry. The public API binds none of it. Tests: three in `tests/base/unit/main/test_modules.py` (order, none, today's), the bindings and a participants test in `test_container_bindings.py` (characterisation tests name no story), and Organizations' `test_providers.py`. RED: `uv run pytest tests/base/unit/main/test_modules.py -q`, an import error; `uv run pytest tests/modules/organizations/unit/main/ioc/test_providers.py tests/base/characterisation/main/test_container_bindings.py -q`, 5 failed. GREEN: the three files, 183 passed; `make check`, 1153 passed, 13 contracts kept.
  - 5d-5. The confirmation email. **Done, 2026-12-11:** `SendAccountDeletedEmail` in Notifications (background; "Your account was deleted", the username and when, in UTC, and "If you didn't ask for this, someone who knew your password did: contact support"; its log names the user's id, never the address), bound for the web app and the worker and subscribed in the web app only, which alone deletes accounts. Tests: `tests/modules/notifications/unit/core/common/events/handlers/test_send_account_deleted_email.py` (3), and the handler lists in Notifications' `test_providers.py`, `test_modules.py` and `test_container_bindings.py`. RED: `uv run pytest tests/modules/notifications/unit tests/base/unit/main/test_modules.py tests/base/characterisation/main/test_container_bindings.py -q`, a missing module. GREEN: `make check`, 1158 passed.
  - 5d-6. The route. **Done, 2026-12-11:** `POST /api/v1/account/delete/` (`src/app/base/inbound/http/account/delete_my_account.py`) with `{"password", "delete_sole_owned": false}`: 204 with the session cookie cleared; 403 for a wrong password, 400 for one that breaks the rules, 401 not logged in; and 409 `{"code": "HTTP_409_CONFLICT", "message", "sole_owned_items": [{"kind", "id", "name"}]}`, answered by the route itself so the list can travel (`SoleOwnedItemsError` is a plain `BaseError`, not a `BusinessTypeError`, which means an invalid value object). A POST to a verb path, like the reset's `password-reset/confirm/`, rather than a DELETE with a body, which some proxies drop; the CSRF check covers it. The cookie app's OpenAPI snapshot gains the route and its three schemas (diffed against a saved copy: additions only; the public API's unchanged). Tests: `tests/base/integration/with_infra/account/test_delete_my_account.py` (4: 204 and gone, the cookie cleared and the old login refused; 403 and kept; 401; the journey, a waiting email about the user gone and the confirmation delivered by the worker's own `_dispatch` to the old address) and `tests/modules/organizations/integration/with_infra/test_account_deletion.py` (3: the last Owner's 409 naming the organization with nothing changed; the box deleting the organization, its member losing access; a co-owned organization needing no box and staying). RED: `make test-docker-file path="tests/base/integration/with_infra/account/test_delete_my_account.py tests/modules/organizations/integration/with_infra/test_account_deletion.py"`, 7 failed (404). GREEN: the same command, 7 passed; `make check`, 1158 passed (after `uv run python -m tests.base.characterisation.main.test_openapi_snapshots`).
  - **End of Steps 5c and 5d, 2026-12-11:** `make test-docker`, 1603 passed, 12 skipped, 5 deselected, in 27:41; migrations 13 passed (`logs/5d-test-docker.log`). The 16 "Unhandled exception" lines are the alerting tests', as before. Against the previous full run only two stories' counts changed, copied into the stories file: SEC.D5.US.J1.A2 16/16 (BU), 9/9 (BI); SEC.D5.US.J1.A3 11/11 (BU), 14/14 (BI).
  - **A gap noticed, not yet decided:** with Celery on, the confirmation email's own outbox row keeps the deleted user's address after it's sent, since relayed rows are kept by default (`CELERY_OUTBOX_RETAIN_AFTER_RELAY=true`), and 5f's purge (shrunk by Decision 69) doesn't clear them. An operator can set that switch to false.
- 5e. ~~Privacy notice route and the recorded version (shrunk by Decision 69).~~ Dropped by Decision 81: the notice is copy, a link on plan 18's sign-up page. SEC.D5.US.J2.A1.
- 5f. `retention purge` command, for ended sessions and old rate-limit counts only (shrunk by Decision 69). SEC.D5.SY.J1.A1. Worth its code: on the default Postgres store every request writes rate-limit rows, and ended sessions stay, so both tables grow for ever. Run by cron through the CLI's existing unattended login (`APP_CLI_USERNAME`, `APP_CLI_PASSWORD`); no role check, since whoever can run the CLI has a shell on the server and only expired rows go; no settings, since each row carries its own expiry. In TDD order:
  - 5f-1. The use case. **Done, 2026-12-11:** `PurgeExpiredData` (`src/app/base/core/commands/purge_expired_data.py`) asks the `ExpiredDataPurger` port (`src/app/base/core/commands/ports/expired_data_purger.py`) to delete what has expired by now, commits, logs and returns the `PurgeCounts`. Test: `tests/base/unit/core/commands/test_purge_expired_data.py` (1). RED: `uv run pytest tests/base/unit/core/commands/test_purge_expired_data.py -v`, a missing module. GREEN: the same command, 1 passed; `make check`, 1159 passed.
  - 5f-2. The Postgres purger. **Done, 2026-12-11:** `SqlaExpiredDataPurger` (`src/app/base/outbound/adapters/sqla_expired_data_purger.py`): one `DELETE ... RETURNING` each on `auth_sessions` (`expiration <= now`, which also catches a session past its absolute lifetime, Decision 53) and `rate_limit_buckets` (`expires_at <= now`), counting the returned keys. Test: `tests/base/integration/with_infra/outbound/adapters/test_sqla_expired_data_purger.py` (1). RED: `make test-docker-file path=tests/base/integration/with_infra/outbound/adapters/test_sqla_expired_data_purger.py`, a missing module. GREEN: the same command, 1 passed; `make check`, 1159 passed (after `rowcount`, which mypy doesn't see on a result, became `RETURNING`).
  - 5f-3. The CLI command. **Done, 2026-12-11:** `retention purge` (`src/app/base/main/cli/retention.py`, one line in `root_group.py`, two bindings in `CliProvider`) prints the counts as JSON; its docstring shows a nightly cron line. What the code taught: the CLI checks a login only when a use case asks who the caller is, so `PurgeExpiredData` now asks (any active account), or wrong credentials would have run it. The characterisation test that pins the CLI's commands gains `retention` and `retention purge`. Tests: `tests/base/integration/with_infra/cli/test_retention_purge.py` (2: the purge prints one ended session deleted; a wrong password is refused), the unit test given a caller. RED: `uv run pytest tests/base/unit/core/commands/test_purge_expired_data.py -q`, a `TypeError` (no caller); `make test-docker-file path=tests/base/integration/with_infra/cli/test_retention_purge.py`, 2 failed (`No such command 'retention'`). GREEN: `make check`, 1159 passed; the same `make test-docker-file`, 2 passed (after the test became a plain function: the CLI's own `asyncio.run` can't start inside an async test).
  - **End of Step 5f, 2026-12-11:** `make test-docker`, 1607 passed, 12 skipped, 5 deselected, in 25:53; migrations 13 passed (`logs/5f-test-docker.log`). The 16 "Unhandled exception" lines are the alerting tests', as before. Against the previous full run only SEC.D5.SY.J1.A1's counts changed: 1/1 (BU), 3/3 (BI), copied into the stories file.
- 5g. Log protection: Docker log rotation on `app` and `worker` (Decision 18), console sender refused in production, no secret in any log. SEC.D5.SY.J1.A2. **Done, 2026-12-17** (Decision 82): a `logging:` block on `app` and `worker` in `docker-compose.yml` (`json-file`, `max-size: "50m"`, `max-file: "10"`); the console sender was already refused in production (Step 0b, Decision 20); "no secrets in logs" is a code-review rule, `AGENTS.md` 5.6. No application code, so no RED or GREEN: no test runs Compose (as in Step 1k-5), and D5's human checks show the rotation with `docker inspect`. `docker compose --profile celery config --quiet` accepted the file, and its full output shows both blocks. **Added 2026-12-20, found by human check 34** (Decision 89): a settings error no longer prints the settings' values. One test in `tests/base/unit/main/config/test_loader.py`, then `hide_input_in_errors=True` in `src/app/base/main/config/loader.py`. RED, `uv run pytest tests/base/unit/main/config/test_loader.py -v`: 1 failed (the fake password was in the error), 58 passed. GREEN, the same file: 59 passed; `make check`: 1162 passed.
- **The end of the plan, 2026-12-20:** `make test-docker`: 1610 passed, 12 skipped, then the 13 migration tests passed (`logs/final-test-docker.log`). The run before it found two faults in the tests themselves, both fixed: `test_a_renewal_near_the_deadline_stops_at_it` failed with a long `SESSION_TTL_MIN` (it assumed the 5-minute default), and the test stack's worker could send real emails when `.secrets` named a real mail server (`docker-compose.test.yml` now always writes them to the log).
- **GitHub's CI, 2026-12-21:** "Check code" failed on pull request 24. CI has no `.env`, and `slotscheck` imports the worker's file, which runs the production safety check; the check loaded every setting before reading `ENVIRONMENT`, and `JWT_SECRET` has no default. Decided by the human maintainer: (a) the check stops outside production after reading `ENVIRONMENT`. RED, `uv run pytest tests/base/unit/main/config/test_production_safety.py -v`: 1 failed (development loaded a setting it doesn't need), 22 passed. GREEN, the same file: 23 passed; `make check`: 1163 passed; `make check-ci` on a copy of the committed files with no `.env`: passed; `make test-docker-file` on `cli/`, `main/` and `test_public_docs_availability.py`: 91 passed.
- 5h. Breach runbook ~~command and~~ docs, as a wiki page (shrunk by Decision 69); outside-services list in the wiki. SEC.D5.OP.J1.A1, A2. **Done, 2026-12-17:** one wiki page, `docs/wiki/content/security/privacy-operator-duties.md`, in a new "Security and Privacy" section of `mkdocs.yml`'s navigation. It holds what to do before launch (register on the Regulator's eServices portal, a contract with every outside service, schedule `retention purge`); the outside services, which today are only the email provider, with what each email and the alert email carry (read from the handlers and `alerting.py`: no error tracking or other outside call exists); how long data is kept (the cron line from `retention.py`, the log rotation, and what isn't purged yet); and the runbook: keep the logs, stop the intruder, decide who was affected, report through eServices, and email a notice with s22(5)'s four parts. What writing it taught: without the admin record (Decision 69) and with logins logging no user, finding the affected accounts is judgement, not a query, and the page says so. No application code, so no RED or GREEN. `uv run mkdocs build --site-dir <scratch>` built the page (its warnings are the source-file links every page has); `uvx pre-commit run typos --all-files` passed, after correcting the spelling in three quotes from 2026-12-11 (two in `AGENTS.md` 2.1, one in Decision 80), noted beside each, as the plan already does elsewhere.

**Step 6. D6 Who may do what** (about 14 cycles)
- 6a to 6c. ~~Key scope columns; organization-limited keys; read-only keys and the walk-every-route test. SEC.D6.IN.J1.A1, A2.~~ Deferred to a future plan (Decision 17).
- 6d. ~~`audit_events` table, triggers, writer port. SEC.D6.OP.J1.A1.~~ Deferred (Decision 69).
- 6e. ~~Each admin action writes its record (one cycle per action).~~ Deferred (Decision 69).
- 6f. Pin what already holds. SEC.D6.AT.J1.A1, A2. **Done, 2026-12-17:** built before plan 17, so the tests already existed and pass at once, with no RED possible; as in Step 5c, only their markers changed. SEC.D6.AT.J1.A1's own criterion asks for its marker beside ORG.D1.US.J2.A1's ("an organization I don't belong to looks as if it doesn't exist"), so every one of that story's 16 markers in `tests/modules/organizations/` gained `@pytest.mark.story("SEC.D6.AT.J1.A1")` (13 on single tests, 3 on whole files). SEC.D6.AT.J1.A2's marker went on the API-key hasher's unit tests (`tests/base/unit/outbound/adapters/test_hmac_sha256_api_key_hasher.py`) and on the integration test that issues a key through the real route and reads Postgres (`test_returns_201_with_a_raw_key_that_is_never_the_stored_hash` in `tests/base/integration/with_infra/api_keys/test_issue_api_key.py`). No new test: that one already proves only the hash is stored, and D6's check 23 shows a stolen hash refused as a key. `make check`: 1159 passed.
  - **End of Steps 5g, 5h and 6f, 2026-12-17:** `make test-docker`, 1607 passed, 12 skipped, 5 deselected, in 24:10; migrations 13 passed (`logs/6f-test-docker.log`). The 16 "Unhandled exception" lines are the alerting tests', as before. Against the 5f run only two stories' counts changed, copied into the stories file: SEC.D6.AT.J1.A1 23/23 (BU), 11/11 (BI); SEC.D6.AT.J1.A2 4/4 (BU), 1/1 (BI).

**Step 7. D7 Running it safely** (about 8 cycles, plus operations work)
- 7a. ~~Upgrade the 29 findings (exact pins), then blocking `pip-audit` in the hook and CI. SEC.D7.OP.J1.A1.~~ Deferred (Decision 83, 2026-12-17); `make pip-audit` keeps warning without blocking.
- 7b. ~~`secrets_dir` with its loader test. SEC.D7.OP.J1.A2.~~ Deferred to a future update (Decision 12).
- 7c. Pin the startup secret checks, ~~and the new database, Redis and SMTP password checks~~. SEC.D7.OP.J1.A3. **Settled, 2026-12-17, with no new code** (Decision 84): the placeholder secrets and the example database password were already refused and tested (Step 0b, 9 unit tests carry the story); the story's criterion now says what's built, and the empty Redis and email passwords are accepted.
- 7d. ~~The optional nginx and certbot service behind the `https` profile, with its local self-signed certificate and `make` target, and~~ the proxy requirements on the deployment wiki page (the nginx service of Decision 14 is deferred by Decision 69 until the first real server exists), ~~backups and restore scripts~~ (outside the template: the operator buys a managed backup from their cloud provider, Decision 85), ~~CI hardening~~ (deferred to the roadmap, Decision 86), and pinning the 127.0.0.1 port binding. SEC.D7.OP.J2.A1, A2, SEC.D7.OP.J3.A2, SEC.D7.AT.J1.A1. Mostly human checks. (`docker-compose.prod.yml`, SEC.D7.OP.J3.A1, is deferred by Decision 13.) **Done, 2026-12-17** (Decision 86):
  - **The proxy requirements:** a new section, "What the HTTPS proxy in front must do", in `docs/wiki/content/docker-deployment/production-deployment.md`. It covers a certificate that renews itself, with `COOKIE_SECURE=true`; refusing plain HTTP rather than redirecting it; nginx's `client_header_timeout` and `client_body_timeout` against slow requests (SEC.D1.T9); and `X-Forwarded-For` with the proxy in `APP_TRUSTED_PROXIES`, with what goes wrong either way. HSTS stays with the app. The same page no longer says rate limiting is missing.
  - **The port binding:** `tests/base/unit/main/test_docker_compose_ports.py` reads `docker-compose.yml` as text, since no YAML library is one of the app's dependencies. It checks that every published port starts with `127.0.0.1:`; it found all 10. A second test checks that Postgres's and Redis's ports are found, so a change in how the file is written can't make the first test pass with nothing checked. The bindings predate plan 17, so the tests pass on their first run, with no RED possible. `uv run pytest tests/base/unit/main/test_docker_compose_ports.py -v`: 2 passed (`logs/7d-ports-host.log`). `make test-docker-file path=tests/base/unit/main/test_docker_compose_ports.py`: 2 passed (`logs/7d-ports-docker-red.log`); the `app` service mounts the project at `/code`, so no `.dockerignore` change was needed. `make check`: 1161 passed, 13 contracts kept (`logs/7d-make-check.log`).
  - **CI hardening:** a checklist line and a note in `docs/plans/0-production-readiness-roadmap.md`, and the matching line in `README.md`'s TODO list (`AGENTS.md` 6.3).
  - **D7's human check:** check 24, the published ports against the running stack (and, since Decision 88, the log rotation too).
  - **End of Step 7d, 2026-12-17:** `make test-docker`, 1609 passed, 12 skipped, 5 deselected, in 23:31; migrations 13 passed (`logs/7d-test-docker.log`). Against the 6f run, only SEC.D7.AT.J1.A1 changed, to 2/2 (BU), copied into the stories file. `uv run mkdocs build` built the page with its new section and anchor; the only warnings were the usual source links (`logs/7d-wiki-build.log`).

**Total, after Decisions 12 to 17:** about 95 cycles (about 24 hours of cycles, including the stories the research added), about 25 hours of per-domain overhead, and about 6 hours for the optional HTTPS service (Decision 14): roughly 54 hours, before subtracting the secret store and the production compose file (Decisions 12, 13), which save about 4 hours, so roughly 50 hours. At about 5 focused hours a day that is about 10 working days, so two weeks is tight and four weeks leaves room. The real limit is the human maintainer's review and human-check time.

## File summary

Settled at each step's RED; the main new places are (built so far: D1, D2, D3, D4's kept steps and D5's 5a to 5d and 5f to 5h):
- `src/app/base/core/common/ports/`: `rate_limit_store.py`, `rate_limit_key_hasher.py`, `utc_clock.py`, `one_time_token_hasher.py` (built); the reset token's store port is `src/app/base/core/commands/ports/password_reset_token_store.py` (built, Step 4b); `breached_password_checker.py` and `audit_recorder.py` (deferred, Decision 69)
- `src/app/base/core/common/value_objects/one_time_token.py` and `src/app/base/outbound/adapters/hmac_sha256_one_time_token_hasher.py` (built, Step 4a)
- `src/app/base/core/common/services/rate_limiter.py`, with `LoginRateLimits` and `login_count_key` (built); `src/app/base/core/commands/rate_limited_issue_api_key.py` (built)
- `src/app/base/outbound/adapters/`: the Postgres and Redis rate-limit stores and the keyed hasher (built, Decision 28); the HIBP checker (deferred, Decision 69)
- `src/app/base/inbound/http/`: the middlewares for request limits, body size, overload, security headers and the metrics token, and `csrf/` (the CSRF signer, rules, middleware, token route and OpenAPI declaration) (built); account routes for the reset (built, Step 4b) and deletion (built, Step 5d; verification is deferred, Decision 69); `csv_download.py` (built, Decision 74). The export routes are each module's own (Organizations': `src/app/modules/organizations/inbound/http/private_api/`, Step 5b)
- `src/app/base/main/`: `csrf.py` (built); in `config/`, the new settings classes, `session_cookie.py`, the production safety check and `loader.py` prefixes (built, more to come)
- `src/app/base/main/cli/`: the CLI login's limit (built); `retention.py`, the `retention purge` command (built, Step 5f; the breach listing is deferred, Decision 69)
- account deletion (built, Step 5d): the ports `src/app/base/core/common/ports/account_deletion_participant.py` and `src/app/base/core/commands/ports/account_eraser.py`, the event `src/app/base/core/common/events/account_deleted.py`, `DeleteMyAccount` in `src/app/base/outbound/auth_ctx/handlers/delete_my_account.py`, `SqlaAccountEraser` in `src/app/base/outbound/adapters/`, `AccountDeletionProvider` in `src/app/base/main/ioc/account_deletion.py`, Organizations' `sqla_account_deletion_participant.py`, and Notifications' `send_account_deleted_email.py`
- the retention purge (built, Step 5f): the port `src/app/base/core/commands/ports/expired_data_purger.py`, `PurgeExpiredData` in `src/app/base/core/commands/purge_expired_data.py`, and `SqlaExpiredDataPurger` in `src/app/base/outbound/adapters/`
- mappings for `rate_limit_buckets`, the `created_at` column on `auth_sessions` and `password_reset_tokens` (built); `audit_events` (deferred, Decision 69)
- `docker-entrypoint.sh`, `docker-compose.yml`, `scripts/makefile/docker_env.sh` and `local_env.sh`, `env.example` (built so far); the `logging:` blocks for Docker's log rotation (built, Step 5g, Decisions 18 and 82); ~~`scripts/backup/`, `.github/workflows/ci.yaml` and `scripts/makefile/pip_audit.sh` (to come)~~ none of them changes (Decisions 83, 85 and 86); `tests/base/unit/main/test_docker_compose_ports.py` (built, Step 7d)
- docs: the stories file's status columns, `docs/wiki/` security pages (`content/security/privacy-operator-duties.md`, built, Step 5h), `docs/wiki/content/docker-deployment/production-deployment.md`, `README.md` and `docs/plans/0-production-readiness-roadmap.md` in step (`AGENTS.md` 6.3), `CHANGELOG.md`

## Verification plan

- Unit tests for every value object, pure function, port fake and use case; integration tests (`with_infra`) for every adapter, middleware and route; each tagged with its `SEC` story.
- Every story with no tests of a kind stays red `0/0` in the stories file until it has them.
- Architecture: `lint-imports` (ports and adapters in `base`, Decision 28; no new cross-module imports) and `mypy`, both in `make check`.
- One full `make test-docker` at the end of every step, before its human checks and its commit.
- The human checks below, per domain, once that domain's journeys are built (`AGENTS.md` 1.3).

## Human checks

Human checks start here. They are written in full, with exact commands, once each domain's journeys are built (`AGENTS.md` 1.3: "Human checks wait until a domain's journeys are built"); until then this section holds the tool setup, which is real now, and each domain's planned checks.

### Setup: the testing tools

These are white-hat tools: run them only against your own app, on your own computer or a server you run. Like every human check, they run against the development stack, and later a local and a remote production stack, never a throwaway one (Decision 16, amended 2026-12-07). The tools that attack (sqlmap, and ZAP's active scan) run only against the local development stack and its seed data; tools that only read may run anywhere (Decision 67). Each runs in Docker or from a cloned folder; nothing is installed system-wide. Reports go into the project's `logs/` folder, which git ignores. Research and sources: `ai_research/17-security/notes/pentest-tools.md`.

**Already needed on the computer:** five programs the checks use. You most likely have them all already:
- `curl` sends the requests to the app;
- `jq` pulls one value, such as a CSRF token, out of a JSON answer;
- `python3` prints JSON one field per line (`python3 -m json.tool`);
- `git` downloads sqlmap (below);
- `docker` runs the app's stack and the testing tools.

To see which are there, without installing or changing anything:

```shell
command -v curl jq python3 git docker  # tools a
```
- `command -v` is built into the shell: it only looks each name up and prints where that program is installed, one line each. A program that's missing prints nothing.
- It installs nothing and changes nothing.

Expect five lines, such as `/usr/bin/curl` and `/usr/bin/docker`, one for each program. If all five are there, there's nothing to install. Only a program with no line needs installing, the usual way for your operating system.

**Every command is tagged.** Each command ends with a comment such as `# check 6b` (check 6, its second command) or `# D1 setup a`. Checks 2, 3 and 27 are each one block of several commands, tagged once, on the last line. The shell ignores everything after `#`, so the command runs exactly as it would without it. Your terminal still shows the line as you typed it, tag included, so when you paste a command and its output into a conversation, the tag says which step it belongs to.

To keep a whole session instead, start recording before the first check:

```shell
script -q logs/human-checks.log  # recording
```
- `script` records everything you type and everything printed into the file named, until you type `exit`; `-q` stops it printing its own start and end messages.
- Your prompt may lose its `(fastapi-clean-example)` prefix, because `script` opens a new shell without the project's virtual environment. That's fine: every command here works without it.

Then run the checks as usual. When you're done, type `exit` (on its own, then Enter), and everything you ran and saw, tags included, is in `logs/human-checks.log`.

**The stack's name.** Commands that reach into a container use `docker compose -p fast-api-clean-template`. That name is this repository's `APP_SERVICE_NAME`, set in its `.secrets`. On a fresh clone it's `env.example`'s `fastapi-clean-example`, so use that, or whatever your own `.secrets` sets.

**If `make upd` stops with `db_pg is unhealthy`,** run the same `make upd` once more. It sometimes happens on a fresh database, and the second run starts everything. It's a known problem, not a failed check (`docs/plans/0-production-readiness-roadmap.md`).

**After every `make upd`, give the app about half a minute** before the next command: it's creating its tables and seeding them. If a command says `Connection refused` or `Connection reset by peer`, the app isn't up yet: wait a little, then run it again.

**Three lines for all the checks after D1.** D1's clean-up adds these to `.secrets`, and the last clean-up removes them. If you start at a later domain, add them first. If your `.secrets` already sets one of them, such as `EMAIL_USE_CONSOLE=false`, change that line instead, so each name appears once:

```
SEED_DB_WITH_TEST_DATA=true
EMAIL_USE_CONSOLE=true
SESSION_TTL_MIN=60
```

- `SEED_DB_WITH_TEST_DATA=true` makes the seed script fill each fresh database with the accounts the checks use. `env.example` has it off.
- `EMAIL_USE_CONSOLE=true` writes every email to the worker's log, never to a real mail server.
- `SESSION_TTL_MIN=60` keeps a login alive for an hour. The default is 5 minutes, which is shorter than it takes a person to work through checks such as 18 and 19, so they would fail with 401 halfway. No check here is about that limit.

On Linux, a container reaches the app on `127.0.0.1:8000` only with `--network host` (https://docs.docker.com/engine/network/drivers/host/), so every container command below uses it.

**oha**, a load generator, to see 429 and 503 (MIT licence, https://github.com/hatoo/oha). Download its official image, about 65 MB:

```
docker pull ghcr.io/hatoo/oha:1.17.0  # tools b
```

- `docker pull` downloads an image without running it.
- `ghcr.io/hatoo/oha:1.17.0` is the image on GitHub's registry, pinned to version 1.17.0.

**ZAP**, OWASP's web scanner, to check headers, cookies, errors and injection (Apache-2.0, https://www.zaproxy.org/). About 1.2 GB:

```
docker pull ghcr.io/zaproxy/zaproxy:2.17.0  # tools c
```

- The full image is needed: the small "bare" one doesn't include the scan scripts.
- **Before any ZAP run** (Decision 16, amended 2026-12-07): even its passive mode (`-S`) calls every route once while reading the OpenAPI file, including log-out and the routes that delete things. Sent as D2's check sends it, with no session cookie and no CSRF token, every write is refused (403 for the missing token) before any route runs, so it changes no data; its requests do count toward your IP address's request limits, so run it after the other checks. Never give a passive scan a session cookie on a stack whose data you want: its writes would then reach the routes. Its active mode, like sqlmap, creates, changes and deletes rows on purpose, so those checks run only against the local development stack, never a production or remote one, and end with `make down` and `make upd`, which start a fresh, freshly seeded database (Decision 67).

**sqlmap**, to try SQL injection (GPL-2.0, https://sqlmap.org). It has no official image; it runs with the computer's Python 3:

```
git clone --depth 1 --branch 1.10.11 https://github.com/sqlmapproject/sqlmap.git ~/tools/sqlmap  # tools d
```

- `--depth 1` downloads only the latest commit, not the whole history.
- `--branch 1.10.11` picks that release.
- `~/tools/sqlmap` is where it lands, outside this project.
- Git ends with a long message about a "detached HEAD" state. That's normal when cloning a release instead of a branch; there's nothing to do.

**testssl.sh**, to check TLS once a deployment has HTTPS in front (its host's or its own proxy) (GPL-2.0, https://testssl.sh). **Skip it for now:** none of checks 1 to 34 uses it, since the development stack has no HTTPS. About 13 MB, when you need it:

```
docker pull ghcr.io/testssl/testssl.sh:3.2  # tools e
```

### Planned checks, by domain

Each will follow its journey, prove its starting state, log in each user at its own start, and end by reading the result back (`AGENTS.md` 1.3).

- **D1:** written in full in "D1 Abuse limits" below.
- **D2:** written in full in "D2 Browser-facing" below.
- **D3:** written in full in "D3 What errors and inputs reveal" below.
- **D4:** written in full in "D4 Account recovery and trust" below. (Email verification and the breached-password check were deferred by Decision 69, and the second factor by Decision 17, with their checks.)
- **D5:** written in full in "D5 Privacy and POPIA" below.
- **D6:** written in full in "D6 Who may do what" below. (The admin record's checks were deferred with it by Decision 69, and the scoped API keys' by Decision 17.)
- **D7:** check 24 is written in full in "D7 Running it safely" below. ~~a blocking `pip-audit` fails on a deliberately pinned vulnerable version in a scratch branch~~ (deferred with it, Decision 83); ~~a backup restored into a fresh stack shows the seeded rows~~ (backups are the cloud provider's, Decision 85). (The `https` profile's checks wait with the nginx service until a real server exists, Decision 69.) ZAP's passive scan from D2's check 8, run again against a remote production server once one exists, behind its host's HTTPS (Decision 16, amended; the local production stack's run waits with the `https` profile): there, `10011` (cookie without `Secure`) and HSTS must pass, which plain HTTP in development can't show.
- **Quick checks:** checks 25 to 34, one for each story the journeys don't reach, after D7 (Decision 88, amended).

### D1 Abuse limits

These checks act as an attacker would: from your own computer, with curl and oha, against the running app. They prove what the tests can't:
- the real stack, with Redis started without Celery (Step 1k), counts and refuses real requests;
- uvicorn's real start-up flags don't let a forged address through;
- a real load tool's concurrency reaches the overload guard;
- the stored counts hold no names or addresses.

What the integration tests already prove well is left to them (Decision 88): the CLI sharing the HTTP login's count, the lock-out ending on its own, and the health probes being uncounted. The sign-up limit, the per-API-key limit, the 413 for a large body, the request limit's 429 and a parameter sent twice each get a quick check after D7 (checks 25 to 28 and 33).

**Up to 5 minutes of these checks are waiting**, written as `sleep` commands. The limits count in clock-aligned one-minute windows, and the minute before still partly counts (the sliding window, Decision 23), so a check whose attempts must land in the same minute starts at the top of one, and a check that needs a clean slate waits for one.

**Where you can take a break:** between any two checks, and before the clean-up. Each check that needs a clean slate or a fresh minute waits for it itself.

**Setup: throwaway settings for this session.** Add these six lines at the end of `.secrets` (lines further down win, so they override anything above them):

```
CELERY_ENABLED=false
RATE_LIMIT_STORE=redis
RATE_LIMIT_LOGIN_PER_USERNAME=3
RATE_LIMIT_LOGIN_WINDOW_S=60
RATE_LIMIT_MAX_REQUESTS_IN_FLIGHT=5
CSRF_ENABLED=false
```

- `CELERY_ENABLED=false` with `RATE_LIMIT_STORE=redis`: Redis must start for the rate limits alone (Decision 45).
- A login limit of 3 per username in a 60-second window: a lock-out and its end take a minute, not 15.
- 5 requests in flight per process: lets a flood from one laptop reach the overload guard's 503.
- `CSRF_ENABLED=false` switches D2's CSRF check off for this session (Decision 55). These checks send raw logins, as a password-guessing script would; with the check on, each would get 403 for its missing CSRF token before the login limits ever counted it. D1's limits don't depend on the CSRF check. This is also the CSRF switch seen off: logins with no token get 401 or 429, never 403. D2's checks show it on.
- Everything else keeps its default: 30 failed logins per IP address, 300 requests a minute per IP address, 1 MiB bodies.

Then stop the stack, and start it again with the new settings:

```shell
make down  # D1 setup a
```

- `make down` stops and removes every container of the stack. The next `make upd` starts a fresh database, filled again by the seed script (Decision 67), so these checks start from the seeded data. It's needed because `make upd` only starts and recreates the containers the new settings ask for; it would leave the `worker` from the old settings running.

```shell
make upd  # D1 setup b
```

- `make upd` writes a fresh `.env` from `env.example` and `.secrets` (working out `COMPOSE_PROFILES` from them), then starts the stack in the background, rebuilding the images.

**Seeded data used:** `peter-parker` (password `SpideySense2024!`). `wade-wilson` is only named, never logged in. `peter-parkr` is a username nobody has.

**Who can do what:** nothing here depends on a role. Every limit applies to everyone, signed in or not, and every request below is sent without a cookie, as an attacker would.

**The responses these checks expect:**
- a wrong password, or a username nobody has: `401`, `{"code": "HTTP_401_UNAUTHORIZED", "message": "Not authenticated."}`;
- past a limit: `429`, `{"code": "HTTP_429_TOO_MANY_REQUESTS", "message": "Too many attempts. Please try again later."}`, with a `Retry-After` header.

1. **Redis runs for the rate limits alone: `redis` and `redis-commander` are up, and no `worker`.**

   **Why:** with `RATE_LIMIT_STORE=redis` the counts live in Redis, so Redis must run even when Celery is off. Before Step 1k it started only with Celery, and every login would have answered 503. Compose starts `redis` under the profile `rate-limit-redis`, and Redis Commander under `rate-limit-redis-development` (Decisions 45 and 47).

   ```shell
   make ps  # check 1
   ```
   - `make ps` lists the stack's running containers (it's `docker compose ps` for the project `make upd` started).

   Expect `app`, `db_pg`, `redis` and `redis-commander` among them, each `Up` (`redis` and `db_pg` also `(healthy)`), and no `worker` and no `flower`: Celery is off. The others (`adminer`, `grafana`, `loki`, `prometheus`, `promtail`, `wiki`) are the development tools and don't matter here.

2. **A burst of wrong passwords locks a username, real or not: 401 three times each, then the same 429 with `Retry-After: 60` for both, and for peter's right password too.**

   **Why:**
   - Past `RATE_LIMIT_LOGIN_PER_USERNAME` failed logins in the login window, further attempts for that username get 429, so a password list can't be run against one account (SEC.D1.AT.J1.A1). `Retry-After` is the whole window, a fixed value, never a countdown.
   - 429 Too Many Requests, not 401: the attempt is refused before its password is looked at. So even the right password is refused, and a guesser learns nothing by guessing right.
   - The refusal must be identical for a real username and one nobody has, or it would tell an attacker which usernames exist (SEC.D3.T4). So the two are side by side: the same request, with only the username changed.

   **Acts on:** `peter-parker` (real) and `peter-parkr` (nobody has it).

   **This is one block on purpose: copy all of it, paste it once, and press Enter.** The limit counts in one-minute windows, and once a new minute starts, the minute before counts only in part (the sliding window, Decision 23, rounded down). So the wrong passwords and the refusals after them must all land in the same minute. Pasted one command at a time, the last ones arrive too late, and a correct app answers 401 where this check expects 429. To run it a second time, wait two minutes first, so the first run's failures no longer count.

   It waits for the next whole minute, sends three wrong passwords for each username, then sends three more logins, each under a line starting `===` that says what it is: the real username, the unknown one (only the username changed), and peter's **right** password (only the password changed):
   ```shell
   sleep $((60 - $(date +%-S)))
   for username in peter-parker peter-parkr; do
     for attempt in 1 2 3; do
       curl -sS -o /dev/null -w "$username, attempt $attempt: %{http_code}\n" -X POST http://localhost:8000/api/v1/account/login/ \
         -H 'Content-Type: application/json' \
         -d "$(jq -n --arg username "$username" '{identifier: $username, password: "Wrong-Password-1"}')"
     done
   done
   echo "=== peter-parker, wrong password"
   curl -sS -D /dev/stderr -X POST http://localhost:8000/api/v1/account/login/ \
     -H 'Content-Type: application/json' \
     -d '{"identifier": "peter-parker", "password": "Wrong-Password-1"}' \
     | python3 -m json.tool
   echo "=== peter-parkr, wrong password"
   curl -sS -D /dev/stderr -X POST http://localhost:8000/api/v1/account/login/ \
     -H 'Content-Type: application/json' \
     -d '{"identifier": "peter-parkr", "password": "Wrong-Password-1"}' \
     | python3 -m json.tool
   echo "=== peter-parker, right password"
   curl -sS -D /dev/stderr -X POST http://localhost:8000/api/v1/account/login/ \
     -H 'Content-Type: application/json' \
     -d '{"identifier": "peter-parker", "password": "SpideySense2024!"}' \
     | python3 -m json.tool  # check 2
   ```
   - `date +%-S` prints the current second of the minute (0 to 59, without a leading zero); `$((60 - …))` works out the seconds left until the next whole minute, and `sleep` waits that long.
   - `for username in peter-parker peter-parkr; do …; done` runs what's inside once per username; the inner `for attempt in 1 2 3` runs the request three times for each.
   - `-sS` keeps curl quiet but still prints its own errors.
   - `-o /dev/null` throws the body away: each one is the 401 body above, and only the status codes matter here.
   - `-w "$username, attempt $attempt: %{http_code}\n"` prints the username, the attempt's number and its status code.
   - `-X POST` sends a POST; `-H 'Content-Type: application/json'` says the body is JSON.
   - `-d "…"` is the body; `jq -n --arg username "$username" '{…}'` builds it as JSON with that username.
   - `\` at a line's end continues the command on the next line.
   - `echo "=== …"` prints a line saying which answer comes next.
   - `-D /dev/stderr` prints the status line and every response header straight to the screen, so only the JSON body goes on through the pipe.
   - `| python3 -m json.tool` prints that body one field per line.

   Expect, after a wait of up to a minute:
   - 6 lines, `peter-parker, attempt 1: 401` to `peter-parker, attempt 3: 401`, then `peter-parkr, attempt 1: 401` to `peter-parkr, attempt 3: 401`. These also prove the starting state: neither username was locked.
   - Under each of the three `===` lines, the same answer: `HTTP/1.1 429 Too Many Requests`, a header `retry-after: 60`, then the 429 body. Only the `date` header may differ.
   - No `set-cookie` header, not even for peter's right password: no session was started.

3. **A forged `X-Forwarded-For` header doesn't escape the per-IP login limit: 30 wrong logins get 401, the 31st gets 429.**

   **Why:**
   - One address may make `RATE_LIMIT_LOGIN_PER_IP` (30) failed logins in the window, so one password can't be tried against many usernames (SEC.D1.AT.J1.A2). Each request below uses a different username, so the per-username limit never steps in.
   - An attacker might claim a fresh address on every request in the `X-Forwarded-For` header, which proxies use to pass on the caller's address. The app believes that header only from a proxy listed in `APP_TRUSTED_PROXIES`, empty here (Step 0a).
   - What only the real stack shows: uvicorn starts with `--no-proxy-headers` (`docker-entrypoint.sh`). Without that flag, uvicorn would believe the forged header itself, before the app's own check ever ran. The tests build the app without uvicorn, so they can't see it.

   **Acts on:** 31 usernames nobody has, `guesser-1` to `guesser-31`, and the addresses `203.0.113.1` to `203.0.113.31` (set aside for documentation, so they belong to nobody).

   **This is one block on purpose: copy all of it, paste it once, and press Enter.** All 31 attempts must land in the same minute; past it, the 30 earlier failures count only in part, and the 31st would get 401.

   It waits until two whole minutes have started, so the minute before holds none of the failed logins from check 2. Then it sends 30 wrong logins, each claiming a different address, and, under the line starting `===`, the 31st in full, with its own username and address:
   ```shell
   sleep $((120 - $(date +%-S)))
   for i in $(seq 1 30); do
     curl -sS -o /dev/null -w "attempt $i: %{http_code}\n" -X POST http://localhost:8000/api/v1/account/login/ \
       -H 'Content-Type: application/json' \
       -H "X-Forwarded-For: 203.0.113.$i" \
       -d "$(jq -n --arg username "guesser-$i" '{identifier: $username, password: "Wrong-Password-1"}')"
   done
   echo "=== attempt 31"
   curl -sS -D /dev/stderr -X POST http://localhost:8000/api/v1/account/login/ \
     -H 'Content-Type: application/json' \
     -H 'X-Forwarded-For: 203.0.113.31' \
     -d '{"identifier": "guesser-31", "password": "Wrong-Password-1"}' \
     | python3 -m json.tool  # check 3
   ```
   - `date +%-S` prints the current second of the minute (0 to 59, without a leading zero); `$((120 - …))` works out the seconds left until the next whole minute, plus one more minute, and `sleep` waits that long.
   - `for i in $(seq 1 30); do …; done` runs the request 30 times, with `$i` from 1 to 30.
   - `-o /dev/null` throws the body away: each one is the 401 body above, and only the status codes matter here.
   - `-w "attempt $i: %{http_code}\n"` prints the attempt's number and its status code.
   - `-H "X-Forwarded-For: 203.0.113.$i"` is the forged header, a different address on each attempt.
   - `jq -n --arg username "guesser-$i" '{…}'` builds the JSON body with that attempt's username.

   - `echo "=== …"` prints a line saying which answer comes next.
   - `-D /dev/stderr` prints the status line and every response header straight to the screen, so only the JSON body goes on through the pipe.
   - `| python3 -m json.tool` prints that body one field per line.

   Expect, after a wait of up to two minutes, 30 lines, `attempt 1: 401` to `attempt 30: 401`. Then, under `=== attempt 31`, `HTTP/1.1 429 Too Many Requests`, `retry-after: 60` and the 429 body: a username never seen before is refused, because the address behind all 31 is the same.

4. **Too many requests at once get 503 straight away: oha's table shows `[503]`.**

   **Why:** one process works on at most `RATE_LIMIT_MAX_REQUESTS_IN_FLIGHT` requests at once (5 here, 100 by default); past that, a new request gets 503 Service Unavailable with `Retry-After: 1` at once, instead of waiting in a queue until everyone times out (SEC.D1.AT.J2.A3), like nginx's `limit_conn`. 503, not 429: the server is busy, the caller did nothing wrong. Logins are used because each one checks a password, which takes a moment, so requests pile up. The tests fill the guard from inside one process; only a real tool's 50 connections at once show it on the real server.

   **Acts on:** `wade-wilson`, sent wrong passwords by 50 clients at once.

   Wait until two whole minutes have started, so the minute before holds none of check 3's 31 failed logins:
   ```shell
   sleep $((120 - $(date +%-S)))  # check 4a
   ```
   - `date +%-S` prints the current second of the minute; `$((120 - …))` is the time to the next whole minute, plus one more minute, and `sleep` waits that long.

   Then 200 wrong logins, 50 at a time:
   ```shell
   docker run --rm --network host ghcr.io/hatoo/oha:1.17.0 --no-tui -n 200 -c 50 -m POST \
     -H 'Content-Type: application/json' \
     -d '{"identifier": "wade-wilson", "password": "Wrong-Password-1"}' \
     http://127.0.0.1:8000/api/v1/account/login/  # check 4b
   ```
   - `docker run --rm` runs oha's image once and removes the container afterwards.
   - `--network host` lets the container reach the app on `127.0.0.1:8000` (see the setup above).
   - `--no-tui` prints a plain report at the end instead of a live screen.
   - `-n 200` sends 200 requests; `-c 50` keeps 50 going at once.
   - `-m POST`, `-H` and `-d` are the method, the header and the body, as in curl.

   Expect a "Status code distribution" section with a `[503]` line. It will also show `[401]` (wade's first 3 wrong passwords) and `[429]` (the rest, past his limit). The numbers vary from run to run with your computer's speed; what matters is that `[503]` is there.

**Clean-up, and back to the default store.** Remove the six lines you added to `.secrets` in the setup, and add these three in their place. **If the file already sets one of them**, such as `EMAIL_USE_CONSOLE=false` for a real mail server, change that line instead, and note its old value to put back at the end. They stay until the last clean-up ("Setup: the testing tools" says what each one does):

```
SEED_DB_WITH_TEST_DATA=true
EMAIL_USE_CONSOLE=true
SESSION_TTL_MIN=60
```

Then stop the stack and start it with the defaults (Postgres keeps the counts, Celery is on again, and so is the CSRF check):

```shell
make down  # D1 clean-up a
```

```shell
make upd  # D1 clean-up b
```

**Prove** the three lines reached the running stack:

```shell
docker compose -p fast-api-clean-template exec worker printenv SEED_DB_WITH_TEST_DATA EMAIL_USE_CONSOLE SESSION_TTL_MIN  # D1 clean-up c
```

- `exec worker` runs a command inside the `worker` container; `printenv` prints the value of each setting named, one per line, and nothing for one that isn't set.

Expect exactly three lines: `true`, `true`, `60`. If not, correct `.secrets` and run both commands above again: with `EMAIL_USE_CONSOLE=false`, every later check sends real emails.

5. **On the default Postgres store, the counts are hashed rows: no username or IP address in any column.**

   **Why:** with `RATE_LIMIT_STORE=postgres`, the default, the counts are rows in `rate_limit_buckets`, and the store sees only a keyed hash of each username and address (Decision 26), so a database dump holds no usernames or addresses. The tests check the hashing with a stand-in hasher; only this read-back shows the real stored rows.

   **Acts on:** `peter-parker`, and the `rate_limit_buckets` table.

   The CSRF check is on again, so a login needs a token first (D2's contract, Step 2c). Get one, keeping its cookie in peter's cookie file:
   ```shell
   CSRF_TOKEN=$(curl -sS http://localhost:8000/api/v1/account/csrf-token/ \
     -c /tmp/peter-parker.cookies \
     | jq -r .csrf_token)  # check 5a
   ```
   - `curl -sS` fetches the token route quietly, still printing its own errors.
   - `-c /tmp/peter-parker.cookies` saves the cookies the response sets (here the `csrf_token` cookie) into that file.
   - `| jq -r .csrf_token` takes the `csrf_token` field out of the JSON answer, as plain text (`-r`).
   - `CSRF_TOKEN=$( … )` keeps that text in a shell variable for the next command.

   Then one wrong login for peter (with the default limits again, 10 per username in 15 minutes, he isn't locked):
   ```shell
   curl -sS -w '%{stderr}%{http_code}\n' -X POST http://localhost:8000/api/v1/account/login/ \
     -b /tmp/peter-parker.cookies \
     -H 'Content-Type: application/json' \
     -H "X-CSRF-Token: $CSRF_TOKEN" \
     -d '{"identifier": "peter-parker", "password": "Wrong-Password-1"}' \
     | python3 -m json.tool  # check 5b
   ```
   - `-w '%{stderr}%{http_code}\n'` prints the status code on its own line, outside the JSON.
   - `-b /tmp/peter-parker.cookies` sends the cookies saved above, so the token's cookie comes back with it.
   - `-H "X-CSRF-Token: $CSRF_TOKEN"` sends the token in the header; the check compares the two.
   - `| python3 -m json.tool` prints the body one field per line.

   Expect `401` and the 401 body. Then every count that is still live, every column:
   ```shell
   docker compose -p fast-api-clean-template exec db_pg psql -U postgres -d clean-example -P pager=off -x -c "SELECT * FROM rate_limit_buckets WHERE expires_at > now() ORDER BY window_start;"  # check 5c
   ```
   - `exec db_pg` runs a command inside the Postgres container; `psql -U postgres -d clean-example` connects as the `postgres` user to the app's database.
   - `-P pager=off` prints the whole answer at once, instead of stopping at `--More--`; `-x` prints each column on its own line; `-c "…"` runs one SQL statement.
   - `SELECT *` returns every column; `WHERE expires_at > now()` keeps only counts still in use; `ORDER BY window_start` sorts them oldest first.

   Expect:
   - every record has exactly four columns: `bucket_key`, `window_start`, `hits` and `expires_at`;
   - every `bucket_key` is 64 letters and digits, and no column holds a username, email or IP address;
   - among them, two records with `hits` 1 and the same `window_start`, on a quarter hour (`:00`, `:15`, `:30` or `:45`, in UTC): peter's failed login per username, and your address's per IP;
   - the other records count every request per minute and per hour (yours, and Prometheus's, which reads `/metrics` every 15 seconds), so how many there are depends on how long the stack has been up.

### D2 Browser-facing

These checks act as a user's browser would, with curl, Swagger UI and ZAP against the running app on its default settings. They prove what the tests can't:
- the real stack hands out and checks CSRF tokens across a real login, with the cookies a real client gets;
- Swagger UI, a real client, can follow the same contract;
- an attacker's scanner finds nothing wrong with the headers and cookies.

What the tests already prove well is left to them (Decision 88): a forged change refused and nothing changed, the security headers, no CORS permission, a token made for another session, a tampered signature, `/public` skipping the check, and the production-only parts below. D1's setup already shows the CSRF switch off, and the absolute session lifetime gets a quick check after D7 (check 29). The last check, 8, is ZAP's passive scan (Decision 16).

**Setup.** Run these after D1's clean-up, with only its three lines added to `.secrets`: every protection is on, the absolute session lifetime is 8 hours, and `ENVIRONMENT=development`. If the stack isn't running, start it:

```shell
make upd  # D2 setup
```

- `make upd` writes a fresh `.env` from `env.example` and `.secrets`, then starts the stack in the background, rebuilding the images.

**This laptop serves plain HTTP**, so `COOKIE_SECURE=false`: the cookies are named `auth_token` and `csrf_token`, without `Secure`, and there's no HSTS header (Decision 52). In production, over HTTPS, they become `__Host-auth_token` and `__Host-csrf_token`, both `Secure`, with HSTS: the integration tests prove that (`test_session_cookie.py`, `test_csrf.py`, `test_security_headers.py`), and D7's checks show it behind a real server's HTTPS (the optional HTTPS service itself is deferred by Decision 69).

**Seeded data used:** `peter-parker` (password `SpideySense2024!`), a USER whose profile has no description.

**Who can do what:** any logged-in user may read and change their own profile. The CSRF check treats everyone the same, logged in or not: every POST, PUT, PATCH and DELETE outside `/public` needs a token, logging in included; reads never do.

**The contract every client follows** (Decision 57):
1. `GET /api/v1/account/csrf-token/` answers `{"csrf_token": "..."}` and sets the `csrf_token` cookie to the same value.
2. Every POST, PUT, PATCH and DELETE sends the token back in the `X-CSRF-Token` header, with the cookie.
3. A response that logs in or out carries a fresh token in its own `X-CSRF-Token` header and cookie; from then on, send that one. In curl, asking the token route again with the saved cookies gives the same fresh token.

**The responses these checks expect:**
- a write without a valid token: `403`, `{"code": "HTTP_403_FORBIDDEN", "message": "Missing or invalid CSRF token."}`.

6. **Logging in needs the CSRF token: without it 403 and no session, even with the right password; with it 200, an `HttpOnly` session cookie and a fresh token.**

   **Why:**
   - Logging in needs a token too (SEC.D2.AT.J1.A2). Without that, another site could log a visitor's browser into the attacker's own account, and whatever the visitor then typed would land where the attacker can read it ("login CSRF"). 403 Forbidden, not 401: the request is refused before its password is looked at.
   - The token is tied to the session, so logging in hands out a fresh one, and a token another site planted before the login is useless after it.
   - The session cookie is `HttpOnly`, so no script in a page can read it (SEC.D2.AT.J1.A4); so is the CSRF cookie, since clients get the token from responses (Decision 57). Both are `SameSite=lax`, a second layer against cross-site sends.
   - The two logins are side by side: the same request, with only the token added. The tests check each part; only this shows the cookies and headers as a real client gets them.

   **Acts on:** `peter-parker`, with his right password.

   The login without a token:
   ```shell
   curl -sS -D /dev/stderr -X POST http://localhost:8000/api/v1/account/login/ \
     -H 'Content-Type: application/json' \
     -d '{"identifier": "peter-parker", "password": "SpideySense2024!"}' \
     | python3 -m json.tool  # check 6a
   ```
   - `-sS` keeps curl quiet but still prints its own errors.
   - `-D /dev/stderr` prints the status line and every response header straight to the screen, so only the JSON body goes on through the pipe.
   - `-X POST` sends a POST; `-H 'Content-Type: application/json'` says the body is JSON; `-d '…'` is the body.
   - `| python3 -m json.tool` prints the body one field per line.
   - `\` at a line's end continues the command on the next line.

   Expect `HTTP/1.1 403 Forbidden`, no `set-cookie` header (no session was started), then the 403 body above.

   Now following the contract. Get a token, saving its cookie in a fresh cookie file for peter:
   ```shell
   CSRF_TOKEN=$(curl -sS http://localhost:8000/api/v1/account/csrf-token/ \
     -c /tmp/peter-parker.cookies \
     | jq -r .csrf_token)  # check 6b
   ```
   - `-c /tmp/peter-parker.cookies` writes the cookies the response sets (here `csrf_token`) into that file, replacing what it held.
   - `| jq -r .csrf_token` takes the `csrf_token` field out of the JSON answer, as plain text (`-r`).
   - `CSRF_TOKEN=$( … )` keeps that text in a shell variable.

   Show it:
   ```shell
   echo "$CSRF_TOKEN"  # check 6c
   ```
   Expect one line: 43 letters, digits, `-` or `_`, then a dot, then 64 hexadecimal characters (the signature).

   The same login, with only the token (and its cookie) added:
   ```shell
   curl -sS -D /dev/stderr -X POST http://localhost:8000/api/v1/account/login/ \
     -b /tmp/peter-parker.cookies \
     -c /tmp/peter-parker.cookies \
     -H 'Content-Type: application/json' \
     -H "X-CSRF-Token: $CSRF_TOKEN" \
     -d '{"identifier": "peter-parker", "password": "SpideySense2024!"}' \
     | python3 -m json.tool  # check 6d
   ```
   - `-b /tmp/peter-parker.cookies` sends the cookies saved in that file, so the token's cookie goes with the request.
   - `-c /tmp/peter-parker.cookies` saves what the response sets (the session and the fresh token) back into it.
   - `-H "X-CSRF-Token: $CSRF_TOKEN"` sends the token in the header; the check compares it with the cookie and checks its signature.

   Expect `HTTP/1.1 200 OK` and, among the headers:
   - `set-cookie: auth_token=…; HttpOnly; Path=/; SameSite=lax`, the session;
   - `set-cookie: csrf_token=…; HttpOnly; Path=/; SameSite=lax`, the fresh token's cookie;
   - `x-csrf-token: …`, the same value as that new `csrf_token` cookie, and different from the token `echo` printed above.

   Neither cookie says `Secure` (plain HTTP, see the setup). Then the body: peter's whole user, with `"username": "peter-parker"`, `"email": "peter.parker@dailybugle.com"` and `"role": "user"`.

   The new session works:
   ```shell
   curl -sS -w '%{stderr}%{http_code}\n' http://localhost:8000/api/v1/account/profile/ \
     -b /tmp/peter-parker.cookies \
     | python3 -m json.tool  # check 6e
   ```
   - `-w '%{stderr}%{http_code}\n'` prints the status code on its own line, outside the JSON.
   - `-b` sends peter's cookies, the session included.

   Expect `200` and peter's whole user, the same as the login's body.

7. **Swagger UI follows the same contract: with the token in its Authorize dialog a change works, and the token from before login is refused.**

    **Why:** Swagger UI sends only what the OpenAPI document declares, and the document declares `X-CSRF-Token` on every write (Decision 58), so Swagger sends it once it's in the Authorize dialog (SEC.D2.AT.J1.A2). Logging in hands out a fresh token, so the one from before is refused until it's replaced, as a forged token planted before login would be.

    **Acts on:** `peter-parker`, in a browser.

    1. Open a private (incognito) window, so no cookie from earlier checks is sent, and go to:
       ```
       http://localhost:8000/docs
       ```
    2. Click **Authorize** (top right). Expect two boxes: `APIKeyCookie` (`auth_token`, in a cookie) and `CsrfToken` (`X-CSRF-Token`, in a header), whose description says to get a token from `GET /api/v1/account/csrf-token/`. Leave `APIKeyCookie` empty: the browser sends the session cookie itself. Click **Close**.
    3. Open `GET /api/v1/account/csrf-token/`, click **Try it out**, then **Execute**. Expect `200` and `{"csrf_token": "…"}`. Copy the token, without its quotes.
    4. Click **Authorize**, paste the token into the `CsrfToken` box, click **Authorize**, then **Close**.
    5. Open `POST /api/v1/account/login/`, click **Try it out**, replace the example body with this, and click **Execute**:
       ```json
       {"identifier": "peter-parker", "password": "SpideySense2024!"}
       ```
       Expect `200` with peter's user, and in **Response headers** an `x-csrf-token` line. Copy its value: the fresh token.
    6. Before using it, try a change with the old token still in the dialog. Open `PATCH /api/v1/account/profile/`, click **Try it out**, replace the example body with this, and click **Execute**:
       ```json
       {"description": "Set from Swagger UI."}
       ```
       Expect `403` and `{"code": "HTTP_403_FORBIDDEN", "message": "Missing or invalid CSRF token."}`: the token from before login no longer matches peter's session.
    7. Click **Authorize**, then **Logout** under `CsrfToken` (this only clears the box), paste the fresh token from step 5, click **Authorize**, then **Close**.
    8. Run the same `PATCH /api/v1/account/profile/` again (the body from step 6 is still there): **Execute**. Expect `200` with `"description": "Set from Swagger UI."`.
    9. Read it back: open `GET /api/v1/account/profile/`, click **Try it out**, then **Execute**. Expect `200` with `"description": "Set from Swagger UI."`.
    10. Put it back: in `PATCH /api/v1/account/profile/`, replace the body with this, and click **Execute**:
        ```json
        {"description": null}
        ```
        Expect `200` with `"description": null`. Close the private window.

8. **ZAP's passive scan of the development stack: the header and cookie rules pass, with three harmless warnings and no failure.**

    **Why:** ZAP, OWASP's best-known web scanner, checks every operation in the OpenAPI document against its own list of known header and cookie problems, as an attacker's tool would: a second opinion on the cookies check 6 shows and on the headers and CORS the integration tests check (Decision 16). The rules that match the stories: `10020` (framing) and `10021` (`nosniff`), `10038` and `10055` (Content-Security-Policy) for SEC.D2.AT.J1.A3; `10010` (cookie without `HttpOnly`) for SEC.D2.AT.J1.A4; `10054` (cookie without `SameSite`) for SEC.D2.AT.J1.A2; `10098` (cross-domain misconfiguration) for SEC.D2.AT.J1.A5; `10011` (cookie without `Secure`) for SEC.D2.AT.J1.A1, which ZAP checks only over HTTPS (https://github.com/zaproxy/zap-extensions/blob/main/addOns/pscanrules/src/main/java/org/zaproxy/zap/extension/pscanrules/CookieSecureFlagScanRule.java#L71), so its `PASS` here, on plain HTTP, says nothing. ZAP's own CSRF rules look for tokens in HTML forms and say nothing useful about a JSON API, so the CSRF check stays with checks 6 and 7. Passive mode sends no attacks; it reads the answers to one request per operation (the research notes: `ai_research/17-security/notes/pentest-tools.md`).

    **Acts on:** the running development stack, as a caller with no session and no CSRF token, so every write it sends is refused with 403 and no data changes. Run it last: its requests count toward your IP address's request limits.

    **First run 2026-12-20:** 116 rules passed, none failed, three warned; the lines below come from that run. If another rule warns, keep the report and say so, and the check is corrected or the finding fixed.

    Download ZAP's image if you haven't yet (about 1.2 GB, see "Setup: the testing tools"):
    ```shell
    docker pull ghcr.io/zaproxy/zaproxy:2.17.0  # check 8a
    ```
    - `docker pull` downloads the image without running it; `:2.17.0` pins the release.

    From the project's root folder, make sure `logs/` exists, so Docker doesn't create it owned by root, where ZAP couldn't write its report:
    ```shell
    mkdir -p logs  # check 8b
    ```
    - `mkdir -p` creates the folder, and says nothing if it's already there.

    Run the passive API scan:
    ```shell
    docker run --rm --network host -v "$(pwd)/logs:/zap/wrk:rw" -t ghcr.io/zaproxy/zaproxy:2.17.0 zap-api-scan.py \
      -t http://127.0.0.1:8000/openapi.json \
      -f openapi \
      -S \
      -r zap-d2-dev.html
    echo "exit code: $?"  # check 8c
    ```
    - `docker run --rm` runs ZAP's image once and removes the container afterwards.
    - `--network host` lets the container reach the app on `127.0.0.1:8000` (see the setup).
    - `-v "$(pwd)/logs:/zap/wrk:rw"` shares the project's `logs/` folder as ZAP's working folder, so its report lands in `logs/`; `$(pwd)` is the folder you're in.
    - `-t`, before the image's name, is Docker's: it gives ZAP a terminal for its progress lines.
    - `zap-api-scan.py` is ZAP's packaged scan for APIs, which reads an OpenAPI document and calls each operation in it.
    - `-t http://127.0.0.1:8000/openapi.json`, after the script's name, is the script's: the OpenAPI document to scan.
    - `-f openapi` says that document is OpenAPI.
    - `-S` is "safe mode": the passive scan only, no attacks.
    - `-r zap-d2-dev.html` writes the full report, inside `logs/`.
    - `echo "exit code: $?"` prints the scan's exit code (`$?` is the exit code of the command just before). It's in the same block so nothing can run in between: paste both together.

    It takes a few minutes. Expect one line per rule, each starting `PASS:`, `WARN-NEW:` or `FAIL-NEW:` with the rule's name and its ID in brackets, and among them:
    - `PASS` for `[10020]`, `[10021]`, `[10038]`, `[10055]`, `[10010]`, `[10054]` and `[10098]`;
    - `WARN-NEW` for `Debug Error Messages [10023]` and `Application Error Disclosure [90022]`, both naming only `/openapi.json`: a false alarm. The words ZAP found, "Internal Server Error", are the API document's own description of a 500, not an error.
    - `WARN-NEW` for `Cross-Origin-Resource-Policy Header Missing or Invalid [90004]`: accepted. OWASP says headers like it are meant for HTML pages and may not be needed by an API that answers with JSON (https://cheatsheetseries.owasp.org/cheatsheets/REST_Security_Cheat_Sheet.html#security-headers).

    and a line counting them, with `FAIL-NEW: 0`. Last comes `exit code: 2`: at least one warning and no failure. `0` would mean no warning at all, `1` a failure, and `3` that the scan itself went wrong. Then open the report in your browser and read each warning's detail:
    ```shell
    xdg-open logs/zap-d2-dev.html  # check 8d
    ```
    - `xdg-open` opens a file in the program your computer uses for it, here the browser.

### D3 What errors and inputs reveal

These checks act as an attacker learning about the app: from what it answers, from how long its answers take, and with the attack tools sqlmap and ZAP. They prove what the tests can't: the real stack's answers and timings on your own machine, and two attacker's tools trying injection against the running app. What the tests already prove well is left to them (Decision 88): the fixed 500 body and its log line (ZAP's active scan looks for error text too), the API-key route's timing, and the public API's own 500. The CLI login's answers, log lines that stay one line, and no shell command or split response each get a quick check after D7 (checks 30 to 32).

**Run them against the local development stack only** (Decision 67): checks 11 and 12 attack it, change data on purpose, and end with a fresh, freshly seeded database.

**Setup.** Add these four lines at the end of `.secrets`:

```
METRICS_TOKEN=local-metrics-token-for-the-d3-checks-0001
RATE_LIMIT_LOGIN_ENABLED=false
RATE_LIMIT_REQUESTS_ENABLED=false
CSRF_ENABLED=false
```

- `METRICS_TOKEN` makes `/metrics` ask for that token (check 9). Development leaves it empty; production needs one of 32 characters or more. While it's set, the local Prometheus can't read `/metrics`, since it sends no token; that's expected.
- The other three switch off the login limit, the request limits and the CSRF check (Decision 55). sqlmap and ZAP send hundreds of requests, which the limits would refuse with 429 long before anything was tested, and the CSRF check would refuse every login they sent. None of the four changes what checks 9 and 10 show.

Then stop the stack, and start it again, which also starts a fresh, freshly seeded database (Decision 67):

```shell
make down  # D3 setup a
```

- `make down` stops and removes the stack's containers.

```shell
make upd  # D3 setup b
```

- `make upd` writes a fresh `.env` from `env.example` and `.secrets`, then starts the stack in the background, rebuilding the images; the seed script fills the new database.

**Seeded data used:** `peter-parker` (password `SpideySense2024!`, a USER) and `miles-morales` (password `WebSlingerHero1!`, an ADMIN, so he may list users). `peter-parkr` is a username nobody has.

**Who can do what:** nothing here depends on a role, except check 11's second run, which needs an ADMIN to reach the users list.

9. **What an attacker shouldn't find looks like a missing route: the old debug route and `/metrics` without its token get the same 404 as a made-up path; with the token, `/metrics` answers.**

    **Why:**
    - `GET /debug/test-error/` raised an error on purpose, in every environment, production included, so anyone could cause a 500 and an alert email on demand (SEC.D3.AT.J1.A1). Step 3a deleted it.
    - `/metrics` lists every route, how busy it is and which errors happen, a map for anyone looking for something to attack (SEC.D3.AT.J1.A5). With `METRICS_TOKEN` set, only a request carrying `Authorization: Bearer` and the token reads it, which is what Prometheus sends; anyone else gets exactly what a missing route gets, so they can't even tell it's there (Decision 65).
    - 404, not 403: there's nothing there to be refused. The three requests are side by side, with only the path changed.

    **Acts on:** `/debug/test-error/`, `/metrics`, and the made-up path `/no-such-route`.

    The old debug route:
    ```shell
    curl -sS -w '%{stderr}%{http_code}\n' http://localhost:8000/debug/test-error/ \
      | python3 -m json.tool  # check 9a
    ```
    - `-sS` keeps curl quiet but still prints its own errors.
    - `-w '%{stderr}%{http_code}\n'` prints the status code on its own line, kept out of the pretty-printer's input (`%{stderr}`).
    - `| python3 -m json.tool` prints the JSON one field per line.

    `/metrics` without the token, with only the path changed:
    ```shell
    curl -sS -w '%{stderr}%{http_code}\n' http://localhost:8000/metrics \
      | python3 -m json.tool  # check 9b
    ```
    A route that doesn't exist, with only the path changed:
    ```shell
    curl -sS -w '%{stderr}%{http_code}\n' http://localhost:8000/no-such-route \
      | python3 -m json.tool  # check 9c
    ```
    Expect all three to show `404` and `{"detail": "Not Found"}`. Then `/metrics` with the token from the setup, showing the first 5 lines:
    ```shell
    curl -sS -w '%{http_code}\n' http://localhost:8000/metrics \
      -H 'Authorization: Bearer local-metrics-token-for-the-d3-checks-0001' \
      | sed -n '1,5p;$p'  # check 9d
    ```
    - `-w '%{http_code}\n'` prints the status code on its own line, after the page.
    - `-H 'Authorization: Bearer …'` sends the token the way Prometheus does.
    - `| sed -n '1,5p;$p'` shows only lines 1 to 5 of the long metrics page and the last line (`$`), the status code. It reads the rest without printing it, so curl isn't cut off mid-page (`head` would be, and curl would print an error).

    Expect five lines of Prometheus's text format, the first two starting `# HELP` and `# TYPE`, then `200`.

10. **The login answers an unknown username and a wrong password alike, in about the same time.**

    **Why:** if an unknown username were answered faster than a wrong password, a script timing the answers could list every real username without ever seeing a different message (SEC.D3.AT.J1.A4). Checking a password is slow on purpose (bcrypt, a quarter of a second or so), and an unknown username used to skip it, answering in a few milliseconds. Now it does the same password work (Decision 60). The tests count the password checks; only the real stack shows the real time. The two usernames differ by one letter: one is real, one isn't.

    **Acts on:** `peter-parker` (real) and `peter-parkr` (nobody has it), with the wrong password `Wrong-Password-1`.

    The real username, timed (the CSRF check is off for D3, see the setup):
    ```shell
    curl -sS -w '%{stderr}%{http_code} in %{time_total} seconds\n' -X POST http://localhost:8000/api/v1/account/login/ \
      -H 'Content-Type: application/json' \
      -d '{"identifier": "peter-parker", "password": "Wrong-Password-1"}' \
      | python3 -m json.tool  # check 10a
    ```
    - `-w '%{stderr}%{http_code} in %{time_total} seconds\n'` prints the status code and how long the whole request took, on its own line, outside the JSON.
    - `-X POST` sends a POST; `-H 'Content-Type: application/json'` says the body is JSON; `-d '…'` is the body.

    The unknown one, with only the username changed:
    ```shell
    curl -sS -w '%{stderr}%{http_code} in %{time_total} seconds\n' -X POST http://localhost:8000/api/v1/account/login/ \
      -H 'Content-Type: application/json' \
      -d '{"identifier": "peter-parkr", "password": "Wrong-Password-1"}' \
      | python3 -m json.tool  # check 10b
    ```
    Expect both to show `401`, `{"code": "HTTP_401_UNAUTHORIZED", "message": "Not authenticated."}`. The first login after `make upd` is slower (0.41 seconds in the 2026-12-20 run), so ignore that pair's times: run both commands a second time and compare those. Expect them within a few hundredths of a second of each other, about 0.15 seconds each on that run's laptop. An unknown username answered in a few thousandths of a second would be the leak.

11. **SQL sent to the app never runs: sqlmap finds no way in, and SQL text that does reach the database, over HTTP or the CLI, is saved as plain text.**

    **Why:** an attacker tries to put SQL into a value they send, so that it runs inside the database (SEC.D3.AT.J2.A1). Every value reaches Postgres as a bound parameter, sent apart from the SQL text, and the sort field, which can't be a parameter, is checked against a fixed list first. sqlmap, the best-known SQL injection tool, sends hundreds of attack variations into one request and watches how the answers change; "not injectable" means none of them got through. But almost none of sqlmap's text reaches the database: a username and a sort field with SQL characters are refused first, and a password is only ever hashed. So the last commands send SQL in values that may hold it, an email address and a description, through HTTP and the CLI, and look at what was stored (added 2026-12-20, when the human maintainer asked why they hadn't seen SQL sent by hand).

    **Acts on:** the login's body (`identifier` and `password`); `sorting_field` on the users list, read as `miles-morales`, an ADMIN; `jessica-jones`'s description (password `AliasInvestig8203!`); and a new user, `sql-check`.

    **First run 2026-12-20:** neither sqlmap run found anything injectable, and the SQL sent by hand was refused or stored as plain text. If sqlmap reports a parameter as injectable, keep its notes in `logs/sqlmap/` and say so: either a real finding, or a false alarm from answers that differ for another reason (a malformed username gets 400, a wrong password 401), to be looked at before the check is corrected.

    From the project's root folder (sqlmap writes its notes into `logs/sqlmap/` there), the login's body:
    ```shell
    python3 ~/tools/sqlmap/sqlmap.py -u http://127.0.0.1:8000/api/v1/account/login/ \
      --data '{"identifier": "peter-parker", "password": "Wrong-Password-1"}' \
      --headers 'Content-Type: application/json' \
      --ignore-code 401 \
      --batch \
      --output-dir "$(pwd)/logs/sqlmap"  # check 11a
    ```
    - `python3 ~/tools/sqlmap/sqlmap.py` runs sqlmap from the folder it was cloned into (see "Setup: the testing tools").
    - `-u …` is the URL to attack; `--data '…'` is the body, which makes the request a POST; sqlmap sees it's JSON and attacks each value in it.
    - `--headers '…'` sends the header saying the body is JSON.
    - `--ignore-code 401` tells sqlmap to carry on when the login answers 401. A wrong password always gets 401, and without this sqlmap stops at its first request, asking for valid credentials.
    - `--batch` answers every question sqlmap would ask with its default, so it runs unattended.
    - `--output-dir "$(pwd)/logs/sqlmap"` keeps sqlmap's notes in the project's `logs/` folder.

    It takes a few minutes. Expect, near the end, `all tested parameters do not appear to be injectable`. sqlmap labels that line `[CRITICAL]` and suggests trying harder; that's the good result, since it means sqlmap found nothing. Then log `miles-morales` in, saving his session cookie (the CSRF check is off for D3, see the setup):
    ```shell
    curl -sS -o /dev/null -w '%{http_code}\n' -X POST http://localhost:8000/api/v1/account/login/ \
      -c /tmp/miles-morales.cookies \
      -H 'Content-Type: application/json' \
      -d '{"identifier": "miles-morales", "password": "WebSlingerHero1!"}'  # check 11b
    ```
    - `-sS` keeps curl quiet but still prints its own errors; `-o /dev/null` throws the body away; `-w '%{http_code}\n'` prints the status code.
    - `-X POST` sends a POST; `-H 'Content-Type: application/json'` says the body is JSON; `-d '…'` is the body.
    - `-c /tmp/miles-morales.cookies` saves the session cookie the login sets.

    Expect `200`. Take the session cookie's value out of that file:
    ```shell
    AUTH_TOKEN=$(awk '$6 == "auth_token" {print $7}' /tmp/miles-morales.cookies)  # check 11c
    ```
    - The cookie file has one cookie per line, in columns; `awk '$6 == "auth_token" {print $7}'` prints the seventh column (the value) of the line whose sixth column (the name) is `auth_token`; `AUTH_TOKEN=$( … )` keeps it in a shell variable.

    Then the users list's sort field, as miles:
    ```shell
    python3 ~/tools/sqlmap/sqlmap.py -u 'http://127.0.0.1:8000/api/v1/users/?sorting_field=username' \
      -p sorting_field \
      --cookie "auth_token=$AUTH_TOKEN" \
      --batch \
      --output-dir "$(pwd)/logs/sqlmap"  # check 11d
    ```
    - `-p sorting_field` attacks only that parameter.
    - `--cookie "auth_token=$AUTH_TOKEN"` sends miles's session cookie with every request, so the admin-only list answers. The session lasts an hour (`SESSION_TTL_MIN=60`), longer than the run.

    Expect, near the end, the same `[CRITICAL]` line: `all tested parameters do not appear to be injectable`: every value outside the list gets 422 before any query runs.

    Now SQL by hand. A CSRF token first (the check is off for D3, but with a token these commands work on any stack):
    ```shell
    CSRF_TOKEN=$(
      curl -sS http://localhost:8000/api/v1/account/csrf-token/ \
        -c /tmp/sql.cookies \
      | jq -r .csrf_token
    )  # check 11e
    ```
    - `-c /tmp/sql.cookies` starts a fresh cookie file holding the token's cookie; `| jq -r .csrf_token` takes the token out of the answer; `CSRF_TOKEN=$( … )` keeps it in a shell variable.

    Try to log in with the classic trick, `'or'1'='1'--`, shaped like an email address so that it reaches the database:
    ```shell
    curl -sS -w '%{stderr}%{http_code}\n' \
      -X POST http://localhost:8000/api/v1/account/login/ \
      -b /tmp/sql.cookies \
      -H 'Content-Type: application/json' \
      -H "X-CSRF-Token: $CSRF_TOKEN" \
      -d "$(jq -n --arg sql "'or'1'='1'--@example.com" \
            '{identifier: $sql, password: "Wrong-Password-1"}')" \
      | python3 -m json.tool  # check 11f
    ```
    - `-w '%{stderr}%{http_code}\n'` prints the status code on its own line, outside the JSON.
    - `-b` sends the token's cookie; `-H "X-CSRF-Token: $CSRF_TOKEN"` sends the token.
    - `jq -n --arg sql "…" '{…}'` builds the JSON body with the SQL text inside, quotes and all.

    Expect `401` and `{"code": "HTTP_401_UNAUTHORIZED", "message": "Not authenticated."}`: nobody has that email address, and the trick didn't make the question true. Then jessica logs in with her real password:
    ```shell
    curl -sS -o /dev/null -w '%{http_code}\n' \
      -X POST http://localhost:8000/api/v1/account/login/ \
      -b /tmp/sql.cookies \
      -c /tmp/sql.cookies \
      -H 'Content-Type: application/json' \
      -H "X-CSRF-Token: $CSRF_TOKEN" \
      -d '{"identifier": "jessica-jones",
           "password": "AliasInvestig8203!"}'  # check 11g
    ```
    - `-o /dev/null` throws the body away; `-c` writes the session cookie back into the file.

    Expect `200`. Her fresh CSRF token:
    ```shell
    CSRF_TOKEN=$(
      curl -sS http://localhost:8000/api/v1/account/csrf-token/ \
        -b /tmp/sql.cookies \
        -c /tmp/sql.cookies \
      | jq -r .csrf_token
    )  # check 11h
    ```
    SQL that would delete the users table, as her description:
    ```shell
    curl -sS -w '%{stderr}%{http_code}\n' \
      -X PATCH http://localhost:8000/api/v1/account/profile/ \
      -b /tmp/sql.cookies \
      -H 'Content-Type: application/json' \
      -H "X-CSRF-Token: $CSRF_TOKEN" \
      -d "$(jq -n --arg sql "x'; DROP TABLE users; --" \
            '{description: $sql}')" \
      | python3 -m json.tool  # check 11i
    ```
    Expect `200` and her whole profile, with `"description": "x'; DROP TABLE users; --"`. The same idea through the CLI, as miles: a new user whose email address is SQL:
    ```shell
    docker compose -p fast-api-clean-template \
      exec app python -m app.base.main.cli \
      -u miles-morales \
      -p 'WebSlingerHero1!' \
      users create-user \
      --username sql-check \
      --email "'or'1'='1'--@example.com" \
      --phone-number 0821000099 \
      --password 'QuickCheck2026!'  # check 11j
    ```
    - `exec app python -m app.base.main.cli` runs the app's CLI inside the `app` container; `-u … -p …` is its login.
    - `users create-user` creates a user from the four values after it.

    Expect JSON with the new user's `id` and `created_at`. Then both rows, as Postgres holds them:
    ```shell
    docker compose -p fast-api-clean-template \
      exec db_pg psql -U postgres -d clean-example -P pager=off -x \
      -c "SELECT *
          FROM users
          WHERE username IN ('jessica-jones', 'sql-check');"  # check 11k
    ```
    - `exec db_pg psql -U postgres -d clean-example` runs Postgres's shell in the database container, on the app's database; `-P pager=off` prints the whole answer at once; `-x` prints each column on its own line; `-c "…"` runs one query.

    Expect two records: jessica's, with `description` holding the `DROP TABLE` text, and `sql-check`'s, with `email` holding the `'or'1'='1'--` text. Both are stored as ordinary text, and the table still answering shows that nothing ran.

12. **ZAP's active scan finds no SQL injection and no error that shows the code.**

    **Why:** ZAP's active scan attacks every route in the OpenAPI document, writes included, with SQL injection, script injection and other attack payloads, and reads each answer for signs that one got through: a second opinion on SEC.D3.AT.J2.A1, and on SEC.D3.AT.J1.A2 (no error text in a response). It sends no session, so it reaches what an anonymous caller can; with the CSRF check off for this run, its writes reach the routes, so it may create accounts and other rows, which the clean-up below throws away (Decision 67).

    **Acts on:** every route in `http://127.0.0.1:8000/openapi.json`, on the local development stack.

    **First run 2026-12-20:** 116 rules passed, none failed, four warned; the lines below come from that run. If another rule warns or fails, keep the report and say so, and the check is corrected or the finding fixed.

    **Most of its time is waiting:** start it, do something else, and come back to its last lines and the report.

    From the project's root folder, make sure `logs/` exists, so Docker doesn't create it owned by root, where ZAP couldn't write its report:
    ```shell
    mkdir -p logs  # check 12a
    ```
    - `mkdir -p` creates the folder, and says nothing if it's already there.

    Run the active scan:
    ```shell
    docker run --rm --network host -v "$(pwd)/logs:/zap/wrk:rw" -t ghcr.io/zaproxy/zaproxy:2.17.0 zap-api-scan.py \
      -t http://127.0.0.1:8000/openapi.json \
      -f openapi \
      -r zap-d3-dev-active.html
    echo "exit code: $?"  # check 12b
    ```
    - `docker run --rm --network host` runs ZAP's image once, able to reach the app on `127.0.0.1:8000`, and removes the container afterwards.
    - `-v "$(pwd)/logs:/zap/wrk:rw"` shares the project's `logs/` folder as ZAP's working folder, so its report lands there.
    - `-t`, before the image's name, gives ZAP a terminal for its progress lines.
    - `zap-api-scan.py -t …/openapi.json -f openapi` reads the OpenAPI document and calls every operation in it.
    - No `-S`, unlike check 8: this time the active scan runs too, which sends the attacks.
    - `-r zap-d3-dev-active.html` writes the full report, inside `logs/`.
    - `echo "exit code: $?"` prints the scan's exit code (`$?` is the exit code of the command just before); paste both together.

    It takes from several minutes to half an hour. Expect, among the lines, `PASS` for every `SQL Injection` rule (`[40018]` is the main one), four warnings, and a line counting them with `FAIL-NEW: 0`:
    - check 8's three. `Application Error Disclosure [90022]` and `Debug Error Messages [10023]` must name only `/openapi.json`; any other address would be a real error message reaching a caller;
    - `Unexpected Content-Type was returned [100001]`, naming `/` and `/docs`: expected, since Swagger UI is a web page and the rest of the API answers with JSON.

    Last comes `exit code: 2` (warnings, no failure); `1` means a failure to look at, and `3` that the scan itself went wrong. Then open the report in your browser and read each warning's detail:
    ```shell
    xdg-open logs/zap-d3-dev-active.html  # check 12c
    ```
    - `xdg-open` opens a file in the program your computer uses for it, here the browser.

**Clean-up, and back to a fresh database.** Remove the four lines D3 added to `.secrets` (`METRICS_TOKEN` and the three switches), then stop the stack and start it again. Checks 11 and 12 may have changed data, and this starts a fresh, freshly seeded database (Decision 67):

```shell
make down  # D3 clean-up a
```

```shell
make upd  # D3 clean-up b
```

### D4 Account recovery and trust

These checks follow two journeys. **peter-parker** forgets his password while someone else is logged into his account, and gets back in with a reset link. Then an admin, **miles-morales**, sets **matt-murdock**'s password while matt is logged in. They prove what the tests can't:
- the real worker sends the emails;
- the link in the email works against the running app;
- the database holds only a hash of the token, read with raw SQL;
- every session really ends.

What the tests already prove well is left to them (Decision 88): a weak new password keeping the link alive, an expired link, a refused change sending no email, and a user changing their own password being emailed.

**Setup.** No setting to change: the development stack sends email to the worker's log (`EMAIL_USE_CONSOLE=true`) and runs Celery (`CELERY_ENABLED=true`). Every email shows up in the `worker` container's log about 5 seconds after the request, once the worker has picked it up from the outbox. The checks count the emails in that log, so they start from a fresh stack, whose log holds none yet. **If you've just run D3's clean-up, the stack is fresh: skip the two commands below.** Otherwise run them. The checks change two seeded passwords, so they end by starting a fresh, freshly seeded database the same way.

```shell
make down  # D4 setup a
```

- `make down` stops and removes the stack's containers, their logs with them.

```shell
make upd  # D4 setup b
```

- `make upd` writes a fresh `.env`, then starts the stack in the background; the seed script fills the new database.

Either way, **prove** emails go to the log before asking for one (checks 14 and 15 read the link from it):

```shell
docker compose -p fast-api-clean-template exec worker printenv SEED_DB_WITH_TEST_DATA EMAIL_USE_CONSOLE SESSION_TTL_MIN  # D4 setup c
```

- `exec worker` runs a command inside the `worker` container; `printenv` prints the value of each setting named, one per line, and nothing for one that isn't set.

Expect exactly three lines: `true`, `true`, `60`. If not, correct those three lines in `.secrets` ("Setup: the testing tools"), then run the two commands above.

**Seeded data used:**
- `peter-parker` (password `SpideySense2024!`, email `peter.parker@dailybugle.com`, a USER);
- `matt-murdock` (password `Daredevil1!!`, email `matt.murdock@nelsonmurdock.com`, a USER);
- `miles-morales` (password `WebSlingerHero1!`, an ADMIN).

`peter.parkr@dailybugle.com` is an email nobody has.

**Who can do what:**
- anyone may ask for a reset link, and anyone holding one may use it, logged in or not;
- a logged-in user may change their own password, with their current one;
- an ADMIN may set a USER's password, never another ADMIN's.

Every password change ends every session of that account, and emails its owner (Decision 71).

13. **Asking for a reset answers 204 for a real email and for one nobody has, and only the real one gets an email.**

    **Why:** the reset form is open to anyone, so if it answered differently for an email with no account, it would list which addresses have accounts (SEC.D4.US.J1.A1, threat SEC.D4.T2). 204 No Content for both: the answer says nothing, and the email goes only to a real account. The two requests are side by side, with only the email changed; the real worker's log shows who was emailed.

    **Acts on:** `peter.parker@dailybugle.com` (peter's) and `peter.parkr@dailybugle.com` (nobody's).

    **Do checks 13, 14 and 15 in one sitting:** the link this check asks for works for 30 minutes, and check 15 uses it. If it has expired by then, start again from this check's first command.

    Asking needs a CSRF token, like every write (D2's contract). Get one, keeping its cookie in a cookie file for whoever is asking:
    ```shell
    CSRF_TOKEN=$(curl -sS http://localhost:8000/api/v1/account/csrf-token/ \
      -c /tmp/reset.cookies \
      | jq -r .csrf_token)  # check 13a
    ```
    - `-sS` keeps curl quiet but still prints its own errors.
    - `-c /tmp/reset.cookies` saves the cookie the response sets into that file.
    - `| jq -r .csrf_token` takes the token out of the JSON answer, as plain text.
    - `CSRF_TOKEN=$( … )` keeps it in a shell variable.

    Ask for peter's email:
    ```shell
    curl -sS -o /dev/null -w '%{http_code}\n' -X POST http://localhost:8000/api/v1/account/password-reset/ \
      -b /tmp/reset.cookies \
      -H 'Content-Type: application/json' \
      -H "X-CSRF-Token: $CSRF_TOKEN" \
      -d '{"email": "peter.parker@dailybugle.com"}'  # check 13b
    ```
    - `-o /dev/null` throws the body away (a 204 has none); `-w '%{http_code}\n'` prints the status code.
    - `-X POST` makes it a POST.
    - `-b /tmp/reset.cookies` sends the token's cookie; `-H "X-CSRF-Token: $CSRF_TOKEN"` sends the token.
    - `-H 'Content-Type: application/json'` says the body is JSON; `-d '…'` is the body.

    Expect `204`. Then the email nobody has, with only the email changed:
    ```shell
    curl -sS -o /dev/null -w '%{http_code}\n' -X POST http://localhost:8000/api/v1/account/password-reset/ \
      -b /tmp/reset.cookies \
      -H 'Content-Type: application/json' \
      -H "X-CSRF-Token: $CSRF_TOKEN" \
      -d '{"email": "peter.parkr@dailybugle.com"}'  # check 13c
    ```
    Expect `204` again. Wait about 5 seconds, then look for reset emails in the worker's log:
    ```shell
    docker compose -p fast-api-clean-template logs --no-log-prefix worker | grep -oE '(Sending password reset email to|Password reset email sent to) [a-z.@]+'  # check 13d
    ```
    - `-p fast-api-clean-template` names the project `make upd` started; `logs --no-log-prefix worker` prints the `worker` container's log without the container name in front of each line.
    - The log is JSON, one long line per entry, so `grep -oE '…'` prints only the part of each line that matches: the handler's two messages, each with the address it emailed.

    Expect exactly two lines, both about peter: `Sending password reset email to peter.parker@dailybugle.com`, then `Password reset email sent to peter.parker@dailybugle.com`. No line mentions `peter.parkr`.

14. **The database keeps only a hash of the token, and the email's link carries the token itself.**

    **Why:** a copy of the database (a backup, a leaked dump) mustn't hold a link that works (SEC.D4.US.J1.A1: "stored only as a hash"). The `password_reset_tokens` table holds a keyed hash of 64 hexadecimal characters; only the email holds the token. The outbox's copy of the email is the accepted exception (Decision 70): it holds the link until it's used or expires.

    **Acts on:** the reset token in peter's email, the one check 13 asked for.

    Take the token out of the link in peter's email, the newest one in the worker's log:
    ```shell
    RESET_TOKEN=$(
      docker compose -p fast-api-clean-template \
        logs --no-log-prefix worker \
      | grep -oE 'reset-password#token=[A-Za-z0-9_-]{43}' \
      | tail -1 \
      | cut -d= -f2
    )  # check 14a
    ```
    - `-p fast-api-clean-template` names the stack (see "Setup: the testing tools"); `logs --no-log-prefix worker` prints the `worker` container's log without the container name in front of each line.
    - `grep -oE '…'` prints only the matching part of each line: the end of the link, `reset-password#token=` and the token's 43 characters.
    - `tail -1` keeps the last one (each email shows the link twice: as a link and as text).
    - `cut -d= -f2` keeps what follows the `=`: the token.

    ```shell
    echo "$RESET_TOKEN"  # check 14b
    ```
    Expect 43 letters, digits, `-` and `_`. **If it prints an empty line, stop:** the email didn't reach the log, and check 15 can't work without the token. Run `D4 setup c` again: `EMAIL_USE_CONSOLE` must be `true`. Then the stored row, read with raw SQL:
    ```shell
    docker compose -p fast-api-clean-template exec db_pg psql -U postgres -d clean-example -P pager=off -x -c "SELECT t.*, now() AS now FROM password_reset_tokens t JOIN users u ON u.id = t.user_id WHERE u.username = 'peter-parker';"  # check 14c
    ```
    - `exec db_pg psql -U postgres -d clean-example` runs Postgres's shell in the database container, as the `postgres` user, on the app's database.
    - `-P pager=off` prints the whole answer at once, instead of stopping at `--More--`; `-x` prints each column on its own line; `-c "…"` runs that one query.

    Expect one row: peter's `user_id`, a `token_hash` of 64 characters `0` to `9` and `a` to `f`, different from the token `echo` printed, and an `expires_at` later than `now`: 30 minutes after check 13 asked for the link, so a little less than 30 minutes ahead. Then the outbox's copy of the email:
    ```shell
    docker compose -p fast-api-clean-template exec db_pg psql -U postgres -d clean-example -P pager=off -x -c "SELECT * FROM event_outbox WHERE event_type LIKE '%PasswordResetRequestedEvent' ORDER BY created_at;"  # check 14d
    ```
    - `SELECT *` shows every column; `WHERE event_type LIKE '%PasswordResetRequestedEvent'` keeps only the reset emails' rows; `ORDER BY created_at` lists them oldest first.

    Expect one row, for `SendPasswordResetEmail`, whose `payload` holds peter's email and a `reset_link` ending in the same token `echo` printed: the accepted copy (Decision 70).

15. **The link sets a new password and logs out the session someone else had open; peter is emailed, and the link never works again.**

    **Why:**
    - Peter's way back in (SEC.D4.US.J1.A1). Setting the password ends every existing session, so whoever got into the account is thrown out. API keys stay, as is the convention (Decision 11).
    - The owner gets "your password was changed" (SEC.D4.SY.J1.A1), so a reset he didn't ask for doesn't go unnoticed.
    - The token works once, so someone who sees the link later (a shared computer's history, a forwarded email) can't use it. 400, not 404: the request itself is wrong; there's no resource to be missing.
    - The tests prove each part; only this follows the real email's link through the running app.

    **Acts on:** peter's account, the reset token in his email (the one check 13 asked for), and a session logged in with his old password before the reset.

    The token from the link in peter's email, the newest one in the worker's log:
    ```shell
    RESET_TOKEN=$(
      docker compose -p fast-api-clean-template \
        logs --no-log-prefix worker \
      | grep -oE 'reset-password#token=[A-Za-z0-9_-]{43}' \
      | tail -1 \
      | cut -d= -f2
    )  # check 15a
    ```
    - `logs --no-log-prefix worker` prints the `worker` container's log; `grep -oE '…'` keeps only the end of each link, `reset-password#token=` and the token's 43 characters; `tail -1` keeps the newest; `cut -d= -f2` keeps what follows the `=`.

    ```shell
    echo "$RESET_TOKEN"  # check 15b
    ```
    Expect 43 letters, digits, `-` and `_`.

    Someone logged in as peter with the old password. A CSRF token for that session's cookie file:
    ```shell
    CSRF_TOKEN=$(curl -sS http://localhost:8000/api/v1/account/csrf-token/ \
      -c /tmp/peter-parker.cookies \
      | jq -r .csrf_token)  # check 15c
    ```
    - `-c /tmp/peter-parker.cookies` starts a fresh cookie file holding the token's cookie; `| jq -r .csrf_token` takes the token out of the answer; `CSRF_TOKEN=$( … )` keeps it in a shell variable.

    The login:
    ```shell
    curl -sS -o /dev/null -w '%{http_code}\n' -X POST http://localhost:8000/api/v1/account/login/ \
      -b /tmp/peter-parker.cookies \
      -c /tmp/peter-parker.cookies \
      -H 'Content-Type: application/json' \
      -H "X-CSRF-Token: $CSRF_TOKEN" \
      -d '{"identifier": "peter-parker", "password": "SpideySense2024!"}'  # check 15d
    ```
    - `-o /dev/null` throws the body away; `-w '%{http_code}\n'` prints the status code.
    - `-b` sends the cookies in the file; `-c` writes back the ones the login sets (the session cookie and a fresh CSRF token).
    - `-H "X-CSRF-Token: $CSRF_TOKEN"` sends the token; `-d '…'` is the JSON body.

    Expect `200`. **Prove** the session works:
    ```shell
    curl -sS -w '%{stderr}%{http_code}\n' http://localhost:8000/api/v1/account/profile/ \
      -b /tmp/peter-parker.cookies \
      | python3 -m json.tool  # check 15e
    ```
    - `-w '%{stderr}%{http_code}\n'` prints the status code on its own line, outside the JSON; `| python3 -m json.tool` prints the JSON one field per line.

    Expect `200` and peter's whole profile, `"username": "peter-parker"`. Now the reset, by someone not logged in, from another cookie file. Its CSRF token:
    ```shell
    CSRF_TOKEN=$(curl -sS http://localhost:8000/api/v1/account/csrf-token/ \
      -c /tmp/reset.cookies \
      | jq -r .csrf_token)  # check 15f
    ```
    The link's token and a new password:
    ```shell
    curl -sS -o /dev/null -w '%{http_code}\n' -X POST http://localhost:8000/api/v1/account/password-reset/confirm/ \
      -b /tmp/reset.cookies \
      -H 'Content-Type: application/json' \
      -H "X-CSRF-Token: $CSRF_TOKEN" \
      -d "$(jq -n --arg token "$RESET_TOKEN" '{token: $token, new_password: "SpideySense2026!"}')"  # check 15g
    ```
    - `jq -n --arg token "$RESET_TOKEN" '{…}'` builds the JSON body with the link's token.

    Expect `204`. The session opened before the reset:
    ```shell
    curl -sS -w '%{stderr}%{http_code}\n' http://localhost:8000/api/v1/account/profile/ \
      -b /tmp/peter-parker.cookies \
      | python3 -m json.tool  # check 15h
    ```
    Expect `401` and `{"code": "HTTP_401_UNAUTHORIZED", "message": "Not authenticated."}`. The new password works, from a fresh cookie file:
    ```shell
    CSRF_TOKEN=$(curl -sS http://localhost:8000/api/v1/account/csrf-token/ \
      -c /tmp/peter-parker.cookies \
      | jq -r .csrf_token)  # check 15i
    ```
    ```shell
    curl -sS -w '%{stderr}%{http_code}\n' -X POST http://localhost:8000/api/v1/account/login/ \
      -b /tmp/peter-parker.cookies \
      -c /tmp/peter-parker.cookies \
      -H 'Content-Type: application/json' \
      -H "X-CSRF-Token: $CSRF_TOKEN" \
      -d '{"identifier": "peter-parker", "password": "SpideySense2026!"}' \
      | python3 -m json.tool  # check 15j
    ```
    Expect `200` and peter's whole profile. Wait about 5 seconds, then peter's "password changed" email:
    ```shell
    docker compose -p fast-api-clean-template \
      logs --no-log-prefix worker \
      | grep -oE \
        -e 'Sending password changed email to [a-z.@]+' \
        -e 'subject=Your password was changed' \
        -e 'was changed on [0-9-]+ [0-9:]+ \(UTC\)' \
        -e 'Password changed email sent to [a-z.@]+'  # check 15k
    ```
    - `grep -oE` prints only the parts of each line that match any of the patterns, one `-e` each: the handler's two messages with the address, the email's subject, and the sentence saying when.

    Expect four lines, in this order: `Sending password changed email to peter.parker@dailybugle.com`; `subject=Your password was changed`; `was changed on` with today's date and time in UTC; `Password changed email sent to peter.parker@dailybugle.com`.

    Last, the same link a second time. A fresh CSRF token for the reset cookie file:
    ```shell
    CSRF_TOKEN=$(curl -sS http://localhost:8000/api/v1/account/csrf-token/ \
      -c /tmp/reset.cookies \
      | jq -r .csrf_token)  # check 15l
    ```
    ```shell
    curl -sS -w '%{stderr}%{http_code}\n' -X POST http://localhost:8000/api/v1/account/password-reset/confirm/ \
      -b /tmp/reset.cookies \
      -H 'Content-Type: application/json' \
      -H "X-CSRF-Token: $CSRF_TOKEN" \
      -d "$(jq -n --arg token "$RESET_TOKEN" '{token: $token, new_password: "SpideySense2027!"}')" \
      | python3 -m json.tool  # check 15m
    ```
    Expect `400` and `{"code": "HTTP_400_BAD_REQUEST", "message": "This link is invalid or has expired."}`. **Prove** the table holds no token for peter any more:
    ```shell
    docker compose -p fast-api-clean-template \
      exec db_pg psql -U postgres -d clean-example -P pager=off -x \
      -c "SELECT t.*
          FROM password_reset_tokens t
          JOIN users u ON u.id = t.user_id
          WHERE u.username = 'peter-parker';"  # check 15n
    ```
    - `exec db_pg psql -U postgres -d clean-example` runs Postgres's shell in the database container, on the app's database; `-P pager=off` prints the whole answer at once, instead of stopping at `--More--`; `-x` prints each column on its own line; `-c "…"` runs one query.

    Expect `(0 rows)`.

16. **An admin sets matt's password: matt's open session gets 401, and matt, not the admin, is emailed.**

    **Why:** a user whose account was taken over asks an admin for a new password, so the attacker's session must stop working too (SEC.D4.AT.J1.A2). The owner is told his password changed (SEC.D4.SY.J1.A1, Decision 71), so an admin can't change it behind his back either. Only ADMIN and above may set a password (the who-can-do-what list above).

    **Acts on:** matt-murdock's account (`e0000000-0000-4000-8000-000000000005`, his fixed seeded id), with a session of his open, and miles-morales, an ADMIN.

    matt logs in first, with his seeded password. A CSRF token for his cookie file:
    ```shell
    CSRF_TOKEN=$(curl -sS http://localhost:8000/api/v1/account/csrf-token/ \
      -c /tmp/matt-murdock.cookies \
      | jq -r .csrf_token)  # check 16a
    ```
    - `-c /tmp/matt-murdock.cookies` starts a fresh cookie file holding the token's cookie; `| jq -r .csrf_token` takes the token out of the answer; `CSRF_TOKEN=$( … )` keeps it in a shell variable.

    ```shell
    curl -sS -o /dev/null -w '%{http_code}\n' -X POST http://localhost:8000/api/v1/account/login/ \
      -b /tmp/matt-murdock.cookies \
      -c /tmp/matt-murdock.cookies \
      -H 'Content-Type: application/json' \
      -H "X-CSRF-Token: $CSRF_TOKEN" \
      -d '{"identifier": "matt-murdock", "password": "Daredevil1!!"}'  # check 16b
    ```
    - `-o /dev/null` throws the body away; `-w '%{http_code}\n'` prints the status code.
    - `-b` sends the cookies in the file; `-c` writes back the session cookie the login sets.
    - `-H "X-CSRF-Token: $CSRF_TOKEN"` sends the token; `-d '…'` is the JSON body.

    Expect `200`. **Prove** his session works:
    ```shell
    curl -sS -w '%{stderr}%{http_code}\n' http://localhost:8000/api/v1/account/profile/ \
      -b /tmp/matt-murdock.cookies \
      | python3 -m json.tool  # check 16c
    ```
    - `-w '%{stderr}%{http_code}\n'` prints the status code on its own line, outside the JSON; `| python3 -m json.tool` prints the JSON one field per line.

    Expect `200` and matt's whole profile, `"username": "matt-murdock"`. Now miles logs in, the same way:
    ```shell
    CSRF_TOKEN=$(curl -sS http://localhost:8000/api/v1/account/csrf-token/ \
      -c /tmp/miles-morales.cookies \
      | jq -r .csrf_token)  # check 16d
    ```
    ```shell
    curl -sS -o /dev/null -w '%{http_code}\n' -X POST http://localhost:8000/api/v1/account/login/ \
      -b /tmp/miles-morales.cookies \
      -c /tmp/miles-morales.cookies \
      -H 'Content-Type: application/json' \
      -H "X-CSRF-Token: $CSRF_TOKEN" \
      -d '{"identifier": "miles-morales", "password": "WebSlingerHero1!"}'  # check 16e
    ```
    Expect `200`. The login handed out a fresh CSRF token; asking the token route with miles's cookies gives it back:
    ```shell
    CSRF_TOKEN=$(curl -sS http://localhost:8000/api/v1/account/csrf-token/ \
      -b /tmp/miles-morales.cookies \
      -c /tmp/miles-morales.cookies \
      | jq -r .csrf_token)  # check 16f
    ```
    miles sets matt's password:
    ```shell
    curl -sS -o /dev/null -w '%{http_code}\n' -X PUT http://localhost:8000/api/v1/users/e0000000-0000-4000-8000-000000000005/password/ \
      -b /tmp/miles-morales.cookies \
      -H 'Content-Type: application/json' \
      -H "X-CSRF-Token: $CSRF_TOKEN" \
      -d '{"password": "Daredevil2026!"}'  # check 16g
    ```
    - `-X PUT` sends a PUT, which sets the password to the body's value.

    Expect `204`. matt's session, opened before:
    ```shell
    curl -sS -w '%{stderr}%{http_code}\n' http://localhost:8000/api/v1/account/profile/ \
      -b /tmp/matt-murdock.cookies \
      | python3 -m json.tool  # check 16h
    ```
    Expect `401` and `{"code": "HTTP_401_UNAUTHORIZED", "message": "Not authenticated."}`. Wait about 5 seconds, then every "password changed" email this stack has sent:
    ```shell
    docker compose -p fast-api-clean-template logs --no-log-prefix worker | grep -oE '(Sending password changed email to|Password changed email sent to) [a-z.@]+'  # check 16i
    ```
    - `grep -oE '…'` prints only the handler's two messages, each with the address it emailed.

    Expect four lines: two for peter's reset (`Sending password changed email to peter.parker@dailybugle.com`, `Password changed email sent to peter.parker@dailybugle.com`), then two for matt (`Sending password changed email to matt.murdock@nelsonmurdock.com`, `Password changed email sent to matt.murdock@nelsonmurdock.com`). No line names miles.

17. **The stored password is a bcrypt hash at work factor 11, never the password.**

    **Why:** a copy of the `users` table mustn't give passwords away (SEC.D4.AT.J1.A1). Each password is first mixed with a server-side secret (the pepper, using HMAC-SHA384), then hashed with bcrypt at work factor 11, which OWASP's Password Storage cheat sheet accepts (its minimum is 10). A bcrypt hash starts with `$2b$11$`: the algorithm, then the work factor. An integration test proves this on a throwaway database; this one-minute look shows it in the database you'd deploy with, after a real reset.

    **Acts on:** peter-parker's row, with the password check 15 set, `SpideySense2026!`.

    ```shell
    docker compose -p fast-api-clean-template exec db_pg psql -U postgres -d clean-example -P pager=off -x -c "SELECT *, convert_from(password_hash, 'UTF8') AS password_hash_as_text FROM users WHERE username = 'peter-parker';"  # check 17
    ```
    - `exec db_pg psql -U postgres -d clean-example` runs Postgres's shell in the database container, on the app's database; `-P pager=off` prints the whole answer at once, instead of stopping at `--More--`; `-x` prints each column on its own line; `-c "…"` runs one query.
    - `convert_from(password_hash, 'UTF8')` shows the stored bytes as text, since bcrypt writes its hash in plain characters.

    Expect peter's whole row, with `password_hash_as_text` starting `$2b$11$` and 60 characters long, and nowhere the text `SpideySense2026!`.

**Clean-up, and back to a fresh database.** These checks changed peter's and matt's passwords, so stop the stack and start it again, which starts a fresh, freshly seeded database:

```shell
make down  # D4 clean-up a
```

```shell
make upd  # D4 clean-up b
```

### D5 Privacy and POPIA

These checks follow a user's personal information through its life: **peter-parker** takes a copy of his, downloaded and then emailed; **jessica-jones**, the only Owner of the Defenders, deletes her account; then the system clears what has expired, and the operator runs the breach runbook. They prove what the tests can't:
- the real download and the real worker's email carry the same file, matching the rows in Postgres;
- a deleted account is really gone from Postgres, with its organization, and the real worker emails the confirmation;
- the real CLI, run as cron would, deletes ended rows;
- the wiki's runbook commands work as written.

What the tests already prove well is left to them (Decision 88): a wrong password refusing a deletion, a co-owned organization needing no box, another member getting 404 for a deleted organization, and waiting emails about a deleted user being cleared. SEC.D5.US.J1.A2 (correcting my information) was built before plan 17; D2's check 7 changes peter's description in Swagger UI and reads it back, and plan 10's checks cover the rest of a profile. The log rotation's check (SEC.D5.SY.J1.A2) reads Docker's real settings, so it sits with D7's, in check 24.

**Setup.** No setting to change: the development stack sends email to the worker's log and runs Celery. The checks look for emails in the worker's log, so they start from a fresh stack, whose log holds none yet. **If you've just run D4's clean-up, the stack is fresh: skip the two commands below.** Otherwise run them:

```shell
make down  # D5 setup a
```

- `make down` stops and removes the stack's containers, their logs with them.

```shell
make upd  # D5 setup b
```

- `make upd` writes a fresh `.env`, then starts the stack in the background, creating each container from `docker-compose.yml` as it is now; the seed script fills the new database.

**Seeded data used:**
- `peter-parker` (password `SpideySense2024!`, email `peter.parker@dailybugle.com`): a MEMBER of the Avengers, the X-Men and the Defenders, and the only Owner of the Daily Bugle;
- `jessica-jones` (password `AliasInvestig8203!`, email `jessica.jones@alias-investigations.com`): the only Owner of the Defenders (`a0000000-0000-4000-8000-000000000003`);
- `luke-cage` (password `PowerMan2024!`): logged out by the runbook's step;
- `miles-morales` (password `WebSlingerHero1!`): the account the CLI logs in as.

**Who can do what:**
- any logged-in user may download or email a copy of their own memberships, and only their own;
- any logged-in user may delete their own account, with their password; the last Owner of an organization must hand it over first, or tick "also delete the organizations I'm the last Owner of";
- `retention purge` runs as any active account, as cron would;
- the runbook's commands run on the server, as whoever has a shell there.

18. **peter takes a copy of his memberships: the download is a CSV file with the same four memberships Postgres holds, and the emailed copy is the same file, sent to his own address.**

    **Why:**
    - POPIA s23 lets a person get a copy of what's held about them, free of charge (SEC.D5.US.J1.A1). Each module offers its own rows as a CSV file (Decision 72); this is Organizations'. `Content-Disposition: attachment` makes a browser or Postman save it as a file. Raw SQL is the yardstick: the file must hold every row of peter's, and only his.
    - The same copy can be asked for by email: 202 Accepted (taken, not done yet), and the worker builds the file and emails it as an attachment, only ever to the account's own address (Decisions 73 and 75). The worker's log names the attachment and its size, never its contents, so personal data stays out of the logs. The same rows make the same file, so its size matches the download's.
    - No test runs the real worker's email, so this is the only proof the two deliveries carry the same file.

    **Acts on:** `peter-parker`'s memberships.

    peter logs in. A CSRF token for his cookie file:
    ```shell
    CSRF_TOKEN=$(curl -sS http://localhost:8000/api/v1/account/csrf-token/ \
      -c /tmp/peter-parker.cookies \
      | jq -r .csrf_token)  # check 18a
    ```
    - `curl -sS` fetches quietly, still printing its own errors; `-c /tmp/peter-parker.cookies` starts a fresh cookie file holding the cookie the response sets.
    - `| jq -r .csrf_token` takes the token out of the JSON answer, as plain text; `CSRF_TOKEN=$( … )` keeps it in a shell variable.

    The login:
    ```shell
    curl -sS -o /dev/null -w '%{http_code}\n' -X POST http://localhost:8000/api/v1/account/login/ \
      -b /tmp/peter-parker.cookies \
      -c /tmp/peter-parker.cookies \
      -H 'Content-Type: application/json' \
      -H "X-CSRF-Token: $CSRF_TOKEN" \
      -d '{"identifier": "peter-parker", "password": "SpideySense2024!"}'  # check 18b
    ```
    - `-o /dev/null` throws the body away; `-w '%{http_code}\n'` prints the status code.
    - `-b` sends the cookies in the file; `-c` writes back the ones the login sets (the session and a fresh CSRF token).
    - `-X POST`, the two `-H` headers and `-d '…'` send the login as JSON, with the token.
    - `\` at a line's end continues the command on the next line.

    Expect `200`. The download, keeping the file in the project's `logs/` folder and printing the response's headers:
    ```shell
    curl -sS -D - -o logs/peter-memberships.csv http://localhost:8000/api/v1/organizations/memberships/export/ \
      -b /tmp/peter-parker.cookies  # check 18c
    ```
    - `-D -` prints the status line and the headers on the screen (`-` means the screen).
    - `-o logs/peter-memberships.csv` writes the body, the CSV file, into that file.
    - `-b` sends peter's session cookie.

    Expect `HTTP/1.1 200 OK`, `content-type: text/csv; charset=utf-8` and `content-disposition: attachment; filename="memberships.csv"`. The file itself:
    ```shell
    cat logs/peter-memberships.csv  # check 18d
    ```
    - `cat` prints the file.

    Expect 5 lines: the header `membership_id,organization_id,organization_name,role,invited_by_username,invited_at,accepted_at,expires_at`, then one line per membership, oldest first: the Daily Bugle (`owner`), made with the organization, then the Avengers, the X-Men and the Defenders (each `member`). Then the same rows in Postgres:
    ```shell
    docker compose -p fast-api-clean-template exec db_pg psql -U postgres -d clean-example -P pager=off -x -c "SELECT m.*, o.name AS organization_name FROM organization_memberships m JOIN organizations o ON o.id = m.organization_id JOIN users u ON u.id = m.user_id WHERE u.username = 'peter-parker' ORDER BY m.created_at;"  # check 18e
    ```
    - `exec db_pg psql -U postgres -d clean-example` opens Postgres's shell in the database container, as the `postgres` user, on the app's database; `-P pager=off` prints the whole answer at once, instead of stopping at `--More--`; `-x` prints each column on its own line; `-c "…"` runs one query.
    - The two `JOIN`s add each membership's organization and owner; `WHERE u.username = 'peter-parker'` keeps peter's; `ORDER BY m.created_at` sorts them oldest first, as the file is.

    Expect 4 records, the same four in the same order: each record's `id` is the file's `membership_id` on the same line, and its `organization_name` and `role` match.

    Now the same copy by email. The login handed out a fresh CSRF token; asking the token route with peter's cookies gives it back:
    ```shell
    CSRF_TOKEN=$(curl -sS http://localhost:8000/api/v1/account/csrf-token/ \
      -b /tmp/peter-parker.cookies \
      -c /tmp/peter-parker.cookies \
      | jq -r .csrf_token)  # check 18f
    ```
    - `-b` sends peter's cookies, so the route answers with the token the login set; `-c` keeps the file up to date.

    The request:
    ```shell
    curl -sS -o /dev/null -w '%{http_code}\n' -X POST http://localhost:8000/api/v1/organizations/memberships/export/email/ \
      -b /tmp/peter-parker.cookies \
      -H "X-CSRF-Token: $CSRF_TOKEN"  # check 18g
    ```
    - `-X POST` with no body: the address is the account's own, never one the request names.

    Expect `202`. Wait about 5 seconds, then the worker's log:
    ```shell
    docker compose -p fast-api-clean-template logs --no-log-prefix worker | grep -oE "Emailing a memberships export for user [0-9a-f-]+|EMAIL \[to=\['peter\.parker@dailybugle\.com'\]\]|EMAIL ATTACHMENT \[filename=memberships\.csv\] \[type=text/csv\] \[[0-9]+ bytes\]|Memberships export emailed for user [0-9a-f-]+"  # check 18h
    ```
    - `-p fast-api-clean-template` names the stack; `logs --no-log-prefix worker` prints the `worker` container's log without the container name in front of each line.
    - The log is JSON, one long line per entry, so `grep -oE 'a|b|c|d'` prints only the parts matching any of the four: the handler's two messages with peter's id, the email's recipient, and the attachment's name, type and size.

    Expect four lines, in this order: `Emailing a memberships export for user` with peter's id; `EMAIL [to=['peter.parker@dailybugle.com']]`; `EMAIL ATTACHMENT [filename=memberships.csv] [type=text/csv] [N bytes]`; `Memberships export emailed for user` with the same id. Then the downloaded file's size, to compare with `N`:
    ```shell
    wc -c < logs/peter-memberships.csv  # check 18i
    ```
    - `wc -c` counts a file's bytes; `<` feeds it the file, so it prints the number alone.

    Expect the same number as the attachment's `N`.

19. **jessica, the Defenders' only Owner, deletes her account: without the box ticked 409 naming the Defenders and nothing changes; with it 204, she's logged out, her row and the Defenders are gone from Postgres, and her old address gets a confirmation.**

    **Why:**
    - Deleting the last Owner would leave the Defenders with nobody who can manage or delete them (SEC.D5.US.J1.A3, Decision 79). So the deletion is refused until she hands it over or ticks the box, and the answer lists what's in the way, so a frontend can show the box. 409 Conflict, not 400: the request is well formed, but it conflicts with the data as it stands. Her password is right, so the refusal is only about the Defenders.
    - Ticking the box deletes the organizations she's the last Owner of, with everything they hold, then her account, so the database's own rules remove her sessions, API keys and memberships (Decisions 79 and 80). Other members lose access, and aren't emailed (accepted, Decision 80).
    - POPIA's 2025 Regulations ask for a written answer to a deletion (Regulation 3.6), so she gets an email at the address the account had. No test runs the real worker, so this is the only proof she does.
    - The two deletions are side by side, with only `delete_sole_owned` changed.

    **Acts on:** `jessica-jones` and the Defenders (`a0000000-0000-4000-8000-000000000003`).

    jessica logs in. A CSRF token:
    ```shell
    CSRF_TOKEN=$(curl -sS http://localhost:8000/api/v1/account/csrf-token/ \
      -c /tmp/jessica-jones.cookies \
      | jq -r .csrf_token)  # check 19a
    ```
    - `-c /tmp/jessica-jones.cookies` starts a fresh cookie file holding the token's cookie; `| jq -r .csrf_token` takes the token out of the answer; `CSRF_TOKEN=$( … )` keeps it.

    The login:
    ```shell
    curl -sS -o /dev/null -w '%{http_code}\n' -X POST http://localhost:8000/api/v1/account/login/ \
      -b /tmp/jessica-jones.cookies \
      -c /tmp/jessica-jones.cookies \
      -H 'Content-Type: application/json' \
      -H "X-CSRF-Token: $CSRF_TOKEN" \
      -d '{"identifier": "jessica-jones", "password": "AliasInvestig8203!"}'  # check 19b
    ```
    - `-o /dev/null` throws the body away; `-w '%{http_code}\n'` prints the status code.
    - `-b` sends the cookies in the file; `-c` writes back the ones the login sets (the session and a fresh CSRF token).
    - `-H "X-CSRF-Token: $CSRF_TOKEN"` sends the token; `-d '…'` is the JSON body.

    Expect `200`. The login handed out a fresh CSRF token; asking the token route with her cookies gives it back:
    ```shell
    CSRF_TOKEN=$(curl -sS http://localhost:8000/api/v1/account/csrf-token/ \
      -b /tmp/jessica-jones.cookies \
      -c /tmp/jessica-jones.cookies \
      | jq -r .csrf_token)  # check 19c
    ```
    **Prove** she owns the Defenders:
    ```shell
    curl -sS -w '%{stderr}%{http_code}\n' http://localhost:8000/api/v1/organizations/ \
      -b /tmp/jessica-jones.cookies \
      | python3 -m json.tool  # check 19d
    ```
    - `-w '%{stderr}%{http_code}\n'` prints the status code on its own line, kept out of the pretty-printer's input; `| python3 -m json.tool` prints the JSON one field per line.

    Expect `200` and one organization, whole: `"id": "a0000000-0000-4000-8000-000000000003"`, `"name": "Defenders"`, `"role": "owner"`; `"total": 1`. Now the deletion, box unticked:
    ```shell
    curl -sS -w '%{stderr}%{http_code}\n' -X POST http://localhost:8000/api/v1/account/delete/ \
      -b /tmp/jessica-jones.cookies \
      -H 'Content-Type: application/json' \
      -H "X-CSRF-Token: $CSRF_TOKEN" \
      -d '{"password": "AliasInvestig8203!", "delete_sole_owned": false}' \
      | python3 -m json.tool  # check 19e
    ```
    - `-d '{"password": …, "delete_sole_owned": false}'` is her current password, and the box unticked.

    Expect `409` and:
    ```json
    {
        "code": "HTTP_409_CONFLICT",
        "message": "You're the last owner of something that would be left without one. Hand it over first, or ask to delete it with your account.",
        "sole_owned_items": [
            {
                "kind": "organization",
                "id": "a0000000-0000-4000-8000-000000000003",
                "name": "Defenders"
            }
        ]
    }
    ```
    **Prove** nothing changed: the same list as before.
    ```shell
    curl -sS -w '%{stderr}%{http_code}\n' http://localhost:8000/api/v1/organizations/ \
      -b /tmp/jessica-jones.cookies \
      | python3 -m json.tool  # check 19f
    ```
    Expect `200`, the same one organization: `"name": "Defenders"`, `"role": "owner"`, `"total": 1`. She is still logged in.

    Her id, read before it's gone:
    ```shell
    JESSICA_ID=$(docker compose -p fast-api-clean-template exec -T db_pg psql -U postgres -d clean-example -tAq -c "SELECT id FROM users WHERE username = 'jessica-jones';")  # check 19g
    ```
    - `exec -T` runs the command without a terminal, so the answer has no stray carriage return.
    - `-tAq` prints only the value: `-t` no headers or footer, `-A` no padding, `-q` no status line.

    ```shell
    echo "$JESSICA_ID"  # check 19h
    ```
    Expect one id. The deletion, box ticked, changing only `delete_sole_owned`:
    ```shell
    curl -sS -D - -o /dev/null -X POST http://localhost:8000/api/v1/account/delete/ \
      -b /tmp/jessica-jones.cookies \
      -H 'Content-Type: application/json' \
      -H "X-CSRF-Token: $CSRF_TOKEN" \
      -d '{"password": "AliasInvestig8203!", "delete_sole_owned": true}'  # check 19i
    ```
    - `-D -` prints the status line and the headers on the screen; `-o /dev/null` throws the body away (a 204 has none).

    Expect `HTTP/1.1 204 No Content` and a `set-cookie: auth_token=…` header with `Max-Age=0`, which tells the browser to drop her session cookie. Her old session cookie:
    ```shell
    curl -sS -w '%{stderr}%{http_code}\n' http://localhost:8000/api/v1/account/profile/ \
      -b /tmp/jessica-jones.cookies \
      | python3 -m json.tool  # check 19j
    ```
    Expect `401` and `{"code": "HTTP_401_UNAUTHORIZED", "message": "Not authenticated."}`. **Prove** her row and the Defenders are gone:
    ```shell
    docker compose -p fast-api-clean-template exec db_pg psql -U postgres -d clean-example -c "SELECT * FROM users WHERE username = 'jessica-jones';"  # check 19k
    ```
    - `exec db_pg psql -U postgres -d clean-example` runs Postgres's shell in the database container, on the app's database; `-c "…"` runs one query.

    Expect `(0 rows)`.
    ```shell
    docker compose -p fast-api-clean-template exec db_pg psql -U postgres -d clean-example -c "SELECT * FROM organizations WHERE id = 'a0000000-0000-4000-8000-000000000003';"  # check 19l
    ```
    Expect `(0 rows)`: with the organization gone, no other member can reach it. Wait about 5 seconds, then the confirmation in the worker's log:
    ```shell
    docker compose -p fast-api-clean-template logs --no-log-prefix worker | grep -oE "Sending account deleted email for user $JESSICA_ID|EMAIL \[to=\['jessica\.jones@alias-investigations\.com'\]\]|subject=Your account was deleted|Account deleted email sent for user $JESSICA_ID"  # check 19m
    ```
    - `$JESSICA_ID` in the pattern matches only her id; the email's recipient and subject come from the same log line.

    Expect four lines, in this order: `Sending account deleted email for user` with her id; `EMAIL [to=['jessica.jones@alias-investigations.com']]`; `subject=Your account was deleted`; `Account deleted email sent for user` with her id.

20. **`retention purge`, run as cron would, deletes ended sessions and finished rate-limit counts, and prints how many.**

    **Why:** sessions and rate-limit counts carry an expiry, but nothing deleted them, so both tables grew for ever, holding who logged in from where for longer than any purpose needs (POPIA s14; SEC.D5.SY.J1.A1, Step 5f). The tests run the command against a test database; this runs it through `make cli` in the real container, as cron would. The `UPDATE` below stands in for a session idling out: it moves the expiry of peter's sessions a minute into the past. The rate-limit counts need no help: every request writes them, and each minute's count finishes two minutes later.

    **Acts on:** `peter-parker`'s sessions, and the `rate_limit_buckets` table. The CLI logs in as `miles-morales`.

    End peter's sessions a minute ago:
    ```shell
    docker compose -p fast-api-clean-template exec db_pg psql -U postgres -d clean-example -c "UPDATE auth_sessions SET expiration = now() - interval '1 minute' WHERE user_id = (SELECT id FROM users WHERE username = 'peter-parker');"  # check 20a
    ```
    - `exec db_pg psql -U postgres -d clean-example` runs Postgres's shell in the database container, on the app's database; `-c "…"` runs one statement.
    - The inner `SELECT` finds peter's user id; `UPDATE … SET expiration = now() - interval '1 minute'` ends every session of his.

    Expect `UPDATE` and a number, at least 1 (the session from check 18). Then how many ended rows each table holds:
    ```shell
    docker compose -p fast-api-clean-template exec db_pg psql -U postgres -d clean-example -c "SELECT (SELECT count(*) FROM auth_sessions WHERE expiration <= now()) AS ended_sessions, (SELECT count(*) FROM rate_limit_buckets WHERE expires_at <= now()) AS finished_counts;"  # check 20b
    ```
    - Each inner `SELECT count(*)` counts one table's rows whose expiry has passed.

    Expect one row: `ended_sessions` at least 1, and `finished_counts` above 0 (Prometheus's reads of `/metrics` and these checks' requests have finished several minutes' counts). Then the purge, as cron runs it:
    ```shell
    make cli args='-u miles-morales -p "WebSlingerHero1!" retention purge'  # check 20c
    ```
    - `make cli args='…'` runs the app's CLI inside the running `app` container; `-u … -p …` is its login (cron's uses `APP_CLI_USERNAME` and `APP_CLI_PASSWORD` instead); `retention purge` is the command.
    - The single quotes around `args` and the double quotes around the password stop your shell from expanding the `!`.

    Expect JSON with two numbers: `"sessions"` and `"rate_limit_counts"`, each at least the matching count above (more may have ended in the seconds between). The same count again, leaving out the last minute, when new rows may have finished since the purge:
    ```shell
    docker compose -p fast-api-clean-template exec db_pg psql -U postgres -d clean-example -c "SELECT (SELECT count(*) FROM auth_sessions WHERE expiration <= now() - interval '1 minute') AS ended_sessions, (SELECT count(*) FROM rate_limit_buckets WHERE expires_at <= now() - interval '1 minute') AS finished_counts;"  # check 20d
    ```
    - `- interval '1 minute'` leaves out rows that ended in the seconds since the purge.

    Expect one row: `ended_sessions` 0 and `finished_counts` 0.

21. **The breach runbook works as written: its commands keep the logs, list the people to tell, and log everyone out.**

    **Why:** when someone gets in, the operator follows the wiki's runbook under pressure, so its commands must work exactly as written (SEC.D5.OP.J1.A1). The same page lists the one outside service and what each email carries (SEC.D5.OP.J1.A2). Deleting every session logs everyone out, the intruder included, because sessions live in the database. No test runs the runbook, so this is its only proof.

    **Acts on:** the wiki page `docs/wiki/content/security/privacy-operator-duties.md`, and `luke-cage`, to show the log-out.

    1. Open the page in the development stack's wiki, under **Security and Privacy**:
       ```
       http://localhost:8001/content/security/privacy-operator-duties/
       ```
       Expect the page "Privacy: Outside Services, Retention and a Breach Runbook". Its "Outside services" section should name one outside service, your email provider, and list what each email carries: welcome, password reset, password changed, account deleted, organization invitation, membership export, and alert emails.
    2. The runbook's step 1, as written there: keep the app's log.
       ```shell
       docker compose -p fast-api-clean-template logs --no-log-prefix --timestamps app > logs/compromise-app.log  # check 21a
       ```
       - `logs --no-log-prefix --timestamps app` prints the `app` container's whole kept log, each line with its time; `>` writes it into the file.

       Then count its lines:
       ```shell
       wc -l logs/compromise-app.log  # check 21b
       ```
       - `wc -l` counts a file's lines.

       Expect a number in the hundreds or more, and the file name.
    3. The runbook's step 3, as written there: the people to tell, here every active account.
       ```shell
       docker compose -p fast-api-clean-template exec db_pg psql -U postgres -d clean-example --csv -c "SELECT username, email FROM users WHERE is_active;" > logs/compromise-recipients.csv  # check 21c
       ```
       - `--csv` prints the rows as CSV, with a header line; `>` writes them into the file.

       Then the first three lines:
       ```shell
       head -3 logs/compromise-recipients.csv  # check 21d
       ```
       - `head -3` prints a file's first 3 lines.

       Expect `username,email`, then two seeded accounts, each a username and an email address. Then whether the deleted account is in the list:
       ```shell
       grep -c jessica-jones logs/compromise-recipients.csv  # check 21e
       ```
       - `grep -c` counts the lines that contain the text.

       Expect `0`: check 19 deleted her account, so she isn't told about a compromise of data the app no longer holds.
    4. The runbook's step 2, logging everyone out, runs last here, because it ends every session, the one you're about to open included. Before it, luke logs in. A CSRF token:
       ```shell
       CSRF_TOKEN=$(curl -sS http://localhost:8000/api/v1/account/csrf-token/ \
         -c /tmp/luke-cage.cookies \
         | jq -r .csrf_token)  # check 21f
       ```
       - `-c /tmp/luke-cage.cookies` starts a fresh cookie file holding the token's cookie; `| jq -r .csrf_token` takes the token out of the answer; `CSRF_TOKEN=$( … )` keeps it.

       The login:
       ```shell
       curl -sS -o /dev/null -w '%{http_code}\n' -X POST http://localhost:8000/api/v1/account/login/ \
         -b /tmp/luke-cage.cookies \
         -c /tmp/luke-cage.cookies \
         -H 'Content-Type: application/json' \
         -H "X-CSRF-Token: $CSRF_TOKEN" \
         -d '{"identifier": "luke-cage", "password": "PowerMan2024!"}'  # check 21g
       ```
       - `-o /dev/null` throws the body away; `-w '%{http_code}\n'` prints the status code.
       - `-b` sends the cookies in the file; `-c` writes back the session cookie the login sets.

       Expect `200`. **Prove** his session works:
       ```shell
       curl -sS -w '%{stderr}%{http_code}\n' http://localhost:8000/api/v1/account/profile/ \
         -b /tmp/luke-cage.cookies \
         | python3 -m json.tool  # check 21h
       ```
       - `-w '%{stderr}%{http_code}\n'` prints the status code on its own line, outside the JSON; `| python3 -m json.tool` prints the JSON one field per line.

       Expect `200` and luke's whole profile, `"username": "luke-cage"`.
    5. The runbook's step 2, as written there: every session at once.
       ```shell
       docker compose -p fast-api-clean-template exec db_pg psql -U postgres -d clean-example -c "DELETE FROM auth_sessions;"  # check 21i
       ```
       - `DELETE FROM auth_sessions;` removes every session.

       Expect `DELETE` and a number, at least 1. The same request as in step 4:
       ```shell
       curl -sS -w '%{stderr}%{http_code}\n' http://localhost:8000/api/v1/account/profile/ \
         -b /tmp/luke-cage.cookies \
         | python3 -m json.tool  # check 21j
       ```
       Expect `401` and `{"code": "HTTP_401_UNAUTHORIZED", "message": "Not authenticated."}`.

### D6 Who may do what

These two checks act as an attacker: one logged in but belonging nowhere, one holding a stolen copy of the database. Both protections were built before plan 17, and their tests carry their stories. They prove, against the running app, what an attacker would actually see. They need no setting and change nothing, so they run on the stack D5 left: jessica and the Defenders being gone changes nothing they use.

**Seeded data used:**
- `wade-wilson` (password `MaximumEffort2024!!!`), who belongs to no organization;
- the Avengers (`a0000000-0000-4000-8000-000000000001`), a real organization, and `a0000000-0000-4000-8000-000000000099`, an id no organization has;
- `peter-parker`'s API key, `Spider-Sense Dev Key` (`d0000000-0000-4000-8000-000000000001`), whose real value the seed script sets to `ak_seed-peter-parker-valid`.

**Who can do what:** only an organization's accepted members may see it or anything in it; an API key acts as its owner on the public API.

22. **An outsider gets the same 404 for a real organization as for one that doesn't exist.**

    **Why:** if a stranger got 403 for a real organization and 404 for a made-up one, the difference would tell them which organizations exist, and probing ids would map them (SEC.D6.AT.J1.A1, the attacker's side of ORG.D1.US.J2.A1). So every organization-scoped request from a non-member gets 404, never 403. The two requests are side by side, with only the organization's id changed.

    **Acts on:** `wade-wilson`, the Avengers (`a0000000-0000-4000-8000-000000000001`), and the id no organization has (`a0000000-0000-4000-8000-000000000099`).

    wade logs in. A CSRF token:
    ```shell
    CSRF_TOKEN=$(curl -sS http://localhost:8000/api/v1/account/csrf-token/ \
      -c /tmp/wade-wilson.cookies \
      | jq -r .csrf_token)  # check 22a
    ```
    - `curl -sS` fetches quietly, still printing its own errors; `-c /tmp/wade-wilson.cookies` starts a fresh cookie file holding the cookie the response sets.
    - `| jq -r .csrf_token` takes the token out of the JSON answer; `CSRF_TOKEN=$( … )` keeps it in a shell variable.

    The login:
    ```shell
    curl -sS -o /dev/null -w '%{http_code}\n' -X POST http://localhost:8000/api/v1/account/login/ \
      -b /tmp/wade-wilson.cookies \
      -c /tmp/wade-wilson.cookies \
      -H 'Content-Type: application/json' \
      -H "X-CSRF-Token: $CSRF_TOKEN" \
      -d '{"identifier": "wade-wilson", "password": "MaximumEffort2024!!!"}'  # check 22b
    ```
    - `-o /dev/null` throws the body away; `-w '%{http_code}\n'` prints the status code.
    - `-b` sends the cookies in the file; `-c` writes back the session the login sets.
    - `-H "X-CSRF-Token: $CSRF_TOKEN"` sends the token; `-d '…'` is the JSON body.
    - `\` at a line's end continues the command on the next line.

    Expect `200`. **Prove** he belongs to no organization:
    ```shell
    curl -sS -w '%{stderr}%{http_code}\n' http://localhost:8000/api/v1/organizations/ \
      -b /tmp/wade-wilson.cookies \
      | python3 -m json.tool  # check 22c
    ```
    - `-w '%{stderr}%{http_code}\n'` prints the status code on its own line, kept out of the pretty-printer's input; `| python3 -m json.tool` prints the JSON one field per line.

    Expect `200`, `"organizations": []` and `"total": 0`. The Avengers' members:
    ```shell
    curl -sS -w '%{stderr}%{http_code}\n' http://localhost:8000/api/v1/organizations/a0000000-0000-4000-8000-000000000001/members/ \
      -b /tmp/wade-wilson.cookies \
      | python3 -m json.tool  # check 22d
    ```
    Expect `404` and `{"code": "HTTP_404_NOT_FOUND", "message": "Organization not found."}`. The same request for the id no organization has, with only the id changed:
    ```shell
    curl -sS -w '%{stderr}%{http_code}\n' http://localhost:8000/api/v1/organizations/a0000000-0000-4000-8000-000000000099/members/ \
      -b /tmp/wade-wilson.cookies \
      | python3 -m json.tool  # check 22e
    ```
    Expect exactly the same: `404` and `{"code": "HTTP_404_NOT_FOUND", "message": "Organization not found."}`.

23. **A stolen copy of the database holds no API key that works: peter's stored hash is refused as a key (401), while his real key works (200).**

    **Why:** the database keeps only a keyed hash of each API key, made with `PASSWORD_PEPPER`, which lives outside the database (SEC.D6.AT.J1.A2). Someone with a copy of the `api_keys` table has the hashes, and the app hashes whatever key it's sent, so sending a hash as a key never matches. 401, as for any key that doesn't work: the answer doesn't say why.

    **Acts on:** `peter-parker`'s key `Spider-Sense Dev Key` (`d0000000-0000-4000-8000-000000000001`).

    What a stolen copy shows for that key, every column:
    ```shell
    docker compose -p fast-api-clean-template exec db_pg psql -U postgres -d clean-example -P pager=off -x -c "SELECT * FROM api_keys WHERE id = 'd0000000-0000-4000-8000-000000000001';"  # check 23a
    ```
    - `exec db_pg psql -U postgres -d clean-example` opens Postgres's shell in the database container, on the app's database; `-P pager=off` prints the whole answer at once, instead of stopping at `--More--`; `-x` prints each column on its own line; `-c "…"` runs one query.

    Expect one record: a `key_hash` of 64 characters `0` to `9` and `a` to `f`, a `key_prefix` of `ak_seed-pet` (the key's first 11 characters, kept so its owner can recognise it), a `label` of `Spider-Sense Dev Key`, and nowhere the whole value `ak_seed-peter-parker-valid`. Keep the hash, as the attacker would:
    ```shell
    STOLEN_HASH=$(docker compose -p fast-api-clean-template exec -T db_pg psql -U postgres -d clean-example -tAq -c "SELECT key_hash FROM api_keys WHERE id = 'd0000000-0000-4000-8000-000000000001';")  # check 23b
    ```
    - `exec -T` runs without a terminal, so the answer has no stray carriage return; `-tAq` prints only the value.

    The stolen hash, sent as the key:
    ```shell
    curl -sS -w '%{stderr}%{http_code}\n' http://localhost:8000/public/v1/account/profile/ \
      -H "X-API-Key: $STOLEN_HASH" \
      | python3 -m json.tool  # check 23c
    ```
    - `-H "X-API-Key: …"` is how the public API takes a key.

    Expect `401` and `{"code": "HTTP_401_UNAUTHORIZED", "message": "Invalid or expired API key."}`. The real key, with only the header's value changed:
    ```shell
    curl -sS -w '%{stderr}%{http_code}\n' http://localhost:8000/public/v1/account/profile/ \
      -H 'X-API-Key: ak_seed-peter-parker-valid' \
      | python3 -m json.tool  # check 23d
    ```
    Expect `200` and peter's whole profile, `"username": "peter-parker"`.

### D7 Running it safely

One check, against the running development stack, with Celery on: Docker's real settings for the running containers, which no test reaches because no test runs Compose. It changes nothing. D7's other kept stories are proven elsewhere:
- **Refusing a short or placeholder secret** (SEC.D7.OP.J1.A3) gets a quick check after D7 (check 34).
- **The proxy requirements** (SEC.D7.OP.J2.A1) are a wiki section, checked by ZAP against a real server once one exists (the planned D7 check above).

24. **The running containers are set up as `docker-compose.yml` says: every published port answers on `127.0.0.1` only, not on the laptop's network address, and the `app` and `worker` logs rotate at 50 MB, keeping 10 files.**

    **Why:**
    - A port published without `127.0.0.1` is open on every address the machine has, and Docker routes it past the machine's firewall, so anyone who can reach the server could talk to Postgres directly and read every row (SEC.D7.AT.J1.A1). `tests/base/unit/main/test_docker_compose_ports.py` proves what `docker-compose.yml` says; this proves the running stack does it: an attempt through the laptop's own network address, as another machine would make, is refused.
    - Production logs are the `app` and `worker` containers' output, and Docker keeps them with no limit unless told otherwise, so personal information in them would be kept for ever (SEC.D5.SY.J1.A2, Decision 82). This is the only proof the limit reaches the running containers.

    **Acts on:** the running containers of the stack.

    Where Docker published each service's ports:
    ```shell
    docker compose -p fast-api-clean-template ps --format 'table {{.Service}}\t{{.Ports}}'  # check 24a
    ```
    - `ps` lists the stack's running containers; `--format 'table {{.Service}}\t{{.Ports}}'` prints a table of each service's name and its published ports.

    Expect one row per running service. Every row that has ports shows them starting `127.0.0.1:`, such as `127.0.0.1:5432->5432/tcp` for `db_pg`, `127.0.0.1:6379->6379/tcp` for `redis` and `127.0.0.1:8000->8000/tcp` for `app`. Services that publish nothing, such as `worker`, show an empty column.

    The laptop's address on its network, the one another machine would use:
    ```shell
    LAN_IP=$(hostname -I | awk '{print $1}')  # check 24b
    ```
    - `hostname -I` lists this machine's network addresses; `awk '{print $1}'` keeps the first; `LAN_IP=$( … )` keeps it in a shell variable.

    ```shell
    echo "$LAN_IP"  # check 24c
    ```
    Expect an address such as `192.168.1.23`, never `127.0.0.1`.

    An attempt to reach Postgres through that address:
    ```shell
    timeout 3 bash -c "echo > /dev/tcp/$LAN_IP/5432" && echo open || echo closed  # check 24d
    ```
    - `/dev/tcp/<address>/<port>` is a bash feature: writing to it opens a network connection to that address and port.
    - `timeout 3` gives up after 3 seconds; `&& echo open || echo closed` prints `open` if the connection was made, `closed` if not.

    Expect `closed`, after two lines from bash saying `Connection refused`. The same attempt through `127.0.0.1`, with only the address changed:
    ```shell
    timeout 3 bash -c "echo > /dev/tcp/127.0.0.1/5432" && echo open || echo closed  # check 24e
    ```
    Expect `open`: the port is there, but only for this machine. If the first attempt printed `open` too, something else on this laptop listens on port 5432 on every address, such as a Postgres installed outside Docker; the `ps` table above still shows where Docker published the stack's.

    The `app` container's logging settings:
    ```shell
    docker inspect --format '{{json .HostConfig.LogConfig}}' $(docker compose -p fast-api-clean-template ps -q app)  # check 24f
    ```
    - `docker compose … ps -q app` prints the `app` container's id; `$( … )` hands it to `docker inspect`.
    - `--format '{{json .HostConfig.LogConfig}}'` prints only the container's logging settings, as JSON.

    Expect `{"Type":"json-file","Config":{"max-file":"10","max-size":"50m"}}`. The worker, with only the service's name changed:
    ```shell
    docker inspect --format '{{json .HostConfig.LogConfig}}' $(docker compose -p fast-api-clean-template ps -q worker)  # check 24g
    ```
    Expect the same: `{"Type":"json-file","Config":{"max-file":"10","max-size":"50m"}}`.

### Quick checks: one for each story the journeys above don't reach

Ten stories are proven well by their tests, so the journeys above leave them out. Each gets one short check here, so every story has been seen working once with your own eyes (`AGENTS.md` 6.1). Each takes a minute or two. They share one setup and one restart.

**Setup.** Add these four lines at the end of `.secrets`:

```
CSRF_ENABLED=false
RATE_LIMIT_SIGNUP_PER_IP=2
RATE_LIMIT_REQUESTS_PER_IP_PER_MINUTE=30
RATE_LIMIT_REQUESTS_PER_KEY_PER_MINUTE=3
```

- `CSRF_ENABLED=false` lets the checks send logins and sign-ups without first fetching a token; nothing here is about the CSRF check, which D2 showed.
- The three lower limits let a few requests reach each limit: 2 sign-ups an hour per IP address, 30 requests a minute per IP address, 3 a minute per API key. The defaults are 10, 300 and 300.

Then stop the stack, and start it again with them:

```shell
make down  # quick setup a
```

- `make down` stops and removes the stack's containers. The next `make upd` starts a fresh, freshly seeded database.

```shell
make upd  # quick setup b
```

- `make upd` writes a fresh `.env` from `env.example` and `.secrets`, then starts the stack in the background.

**Seeded data used:** `peter-parker` (password `SpideySense2024!`, the API key `ak_seed-peter-parker-valid`, and a member of 4 organizations), `matt-murdock`'s API key `ak_seed-matt-murdock-valid`, and `miles-morales` (password `WebSlingerHero1!`, an ADMIN, for the CLI).

25. **Past the sign-up limit, a sign-up gets 429: two from your address work, the third is refused.**

    **Why:** a script signing up thousands of accounts would have accounts to abuse the system with (SEC.D1.AT.J1.A3). Past `RATE_LIMIT_SIGNUP_PER_IP` (2 here) sign-ups from one address in the hour, the rest get 429, with a `Retry-After` of the whole hour. The third uses new details of its own, so it's refused for the limit, not because anything is taken.

    **Acts on:** three new accounts, `quick-check-1` to `quick-check-3`.

    **Don't start it in the last 5 minutes of an hour:** the limit counts in clock hours, so all three must land in the same one.

    The first sign-up:
    ```shell
    curl -sS -w '%{stderr}%{http_code}\n' -X POST http://localhost:8000/api/v1/account/signup/ \
      -H 'Content-Type: application/json' \
      -d '{"username": "quick-check-1", "password": "QuickCheck2026!", "email": "quick.check.1@example.com", "phone_number": "0821000091"}' \
      | python3 -m json.tool  # check 25a
    ```
    - `-sS` keeps curl quiet but still prints its own errors; `-w '%{stderr}%{http_code}\n'` prints the status code on its own line, outside the JSON.
    - `-X POST` sends a POST; `-H 'Content-Type: application/json'` says the body is JSON; `-d '…'` is the body.
    - `| python3 -m json.tool` prints the JSON one field per line.

    Expect `200` and the new user, whole, with `"username": "quick-check-1"`. The second, with each detail changed to its own:
    ```shell
    curl -sS -w '%{stderr}%{http_code}\n' -X POST http://localhost:8000/api/v1/account/signup/ \
      -H 'Content-Type: application/json' \
      -d '{"username": "quick-check-2", "password": "QuickCheck2026!", "email": "quick.check.2@example.com", "phone_number": "0821000092"}' \
      | python3 -m json.tool  # check 25b
    ```
    Expect `200` and `"username": "quick-check-2"`. The third, showing its headers too:
    ```shell
    curl -sS -D /dev/stderr -X POST http://localhost:8000/api/v1/account/signup/ \
      -H 'Content-Type: application/json' \
      -d '{"username": "quick-check-3", "password": "QuickCheck2026!", "email": "quick.check.3@example.com", "phone_number": "0821000093"}' \
      | python3 -m json.tool  # check 25c
    ```
    - `-D /dev/stderr` prints the status line and every response header straight to the screen, so only the JSON body goes on through the pipe.

    Expect `HTTP/1.1 429 Too Many Requests`, `retry-after: 3600`, then `{"code": "HTTP_429_TOO_MANY_REQUESTS", "message": "Too many attempts. Please try again later."}`.

26. **A body over 1 MiB gets 413, in the app's JSON shape.**

    **Why:** a few huge request bodies could exhaust the server's memory (SEC.D1.AT.J2.A2). A body bigger than `RATE_LIMIT_MAX_BODY_BYTES` (1 MiB) is refused before it's read, like nginx's `client_max_body_size`. 413 Content Too Large is the status for exactly this, in the app's usual `{"code", "message"}` shape (Decision 40).

    **Acts on:** the login route, sent 2 MiB of zero bytes.

    ```shell
    head -c 2097152 /dev/zero | curl -sS -w '%{stderr}%{http_code}\n' -X POST http://localhost:8000/api/v1/account/login/ \
      -H 'Content-Type: application/json' \
      --data-binary @- \
      | python3 -m json.tool  # check 26
    ```
    - `head -c 2097152 /dev/zero` produces 2,097,152 zero bytes (2 MiB); `|` feeds them to curl.
    - `-w '%{stderr}%{http_code}\n'` prints the status code on its own line; `-X POST` sends a POST; `-H …` says the body is JSON.
    - `--data-binary @-` sends what curl reads from the pipe as the body, byte for byte.
    - `| python3 -m json.tool` prints the JSON one field per line.

    Expect `413` and `{"code": "HTTP_413_CONTENT_TOO_LARGE", "message": "Request body is too large."}`.

27. **One API key is limited on its own: past 3 requests a minute matt's key gets 429, while peter's key, from the same address, still works.**

    **Why:** an attacker with one API key could spread a flood over many IP addresses, so the per-IP limits never stop it (SEC.D1.AT.J2.A4). The key has its own count, whatever address it comes from. peter's key working straight after shows the refusal is about matt's key, not your address.

    **Acts on:** `matt-murdock`'s key `ak_seed-matt-murdock-valid` and `peter-parker`'s key `ak_seed-peter-parker-valid`.

    **This is one block on purpose: copy all of it, paste it once, and press Enter.** The four requests with matt's key must land in the same minute, or the fourth gets 200 where this check expects 429. To run it a second time, wait two minutes first.

    It waits for the next whole minute, sends three requests with matt's key, then, each under a line starting `===`, the fourth with matt's key and one with peter's (only the key changed):
    ```shell
    sleep $((60 - $(date +%-S)))
    for attempt in 1 2 3; do
      curl -sS -o /dev/null -w "matt's key, request $attempt: %{http_code}\n" http://localhost:8000/public/v1/account/profile/ \
        -H 'X-API-Key: ak_seed-matt-murdock-valid'
    done
    echo "=== matt's key, request 4"
    curl -sS -D /dev/stderr http://localhost:8000/public/v1/account/profile/ \
      -H 'X-API-Key: ak_seed-matt-murdock-valid' \
      | python3 -m json.tool
    echo "=== peter's key"
    curl -sS -D /dev/stderr http://localhost:8000/public/v1/account/profile/ \
      -H 'X-API-Key: ak_seed-peter-parker-valid' \
      | python3 -m json.tool  # check 27
    ```
    - `date +%-S` prints the current second of the minute; `$((60 - …))` works out the seconds to the next whole minute, and `sleep` waits that long.
    - `for attempt in 1 2 3; do …; done` sends the same request three times.
    - `-o /dev/null` throws each body away; `-w "…: %{http_code}\n"` prints the request's number and its status code.
    - `-H 'X-API-Key: …'` is how the public API takes a key.

    - `echo "=== …"` prints a line saying which answer comes next.
    - `-D /dev/stderr` prints the status line and the headers straight to the screen; the body goes on through the pipe, and `| python3 -m json.tool` prints it one field per line.

    Expect, after a wait of up to a minute:
    - `matt's key, request 1: 200` to `matt's key, request 3: 200`;
    - under `=== matt's key, request 4`, `HTTP/1.1 429 Too Many Requests`, a `retry-after` header, then the 429 body;
    - under `=== peter's key`, `HTTP/1.1 200 OK` and peter's whole profile, `"username": "peter-parker"`.

28. **A query parameter sent twice is read once, as its last value: `limit=1&limit=2` lists 2 organizations.**

    **Why:** if validation checked one copy of a parameter while the code used the other, an attacker could slip a value past the checks (SEC.D1.AT.J3.A1). FastAPI reads exactly one, the last one sent, which is also the one it validated.

    **Acts on:** `peter-parker`'s organizations, read with his key; he belongs to 4.

    ```shell
    curl -sS -w '%{stderr}%{http_code}\n' 'http://localhost:8000/public/v1/organizations/?limit=1&limit=2' \
      -H 'X-API-Key: ak_seed-peter-parker-valid' \
      | python3 -m json.tool  # check 28
    ```
    - The quotes around the URL stop your shell from reading `&` as "run in the background".
    - `limit=1&limit=2` sends the same parameter twice.

    Expect `200`, exactly 2 organizations in `"organizations"`, each whole, and `"total": 4`: the last value, 2, was used.

29. **A session used all along still ends at its absolute lifetime: 401.**

    **Why:** with the idle limit alone, a stolen session cookie used every few minutes would never stop working; the absolute lifetime ends a session 8 hours after its login, however busy (SEC.D2.AT.J1.A6, Decision 53). The `UPDATE` below stands in for those hours: it moves the login 9 hours back, and the idle limit 4 minutes ahead, so only the absolute lifetime can end it.

    **Acts on:** `peter-parker`'s new session.

    peter logs in (the CSRF check is off for these checks):
    ```shell
    curl -sS -o /dev/null -w '%{http_code}\n' -X POST http://localhost:8000/api/v1/account/login/ \
      -c /tmp/peter-parker.cookies \
      -H 'Content-Type: application/json' \
      -d '{"identifier": "peter-parker", "password": "SpideySense2024!"}'  # check 29a
    ```
    - `-o /dev/null` throws the body away; `-w '%{http_code}\n'` prints the status code.
    - `-c /tmp/peter-parker.cookies` starts a fresh cookie file holding the session cookie the login sets.

    Expect `200`. The session works:
    ```shell
    curl -sS -w '%{stderr}%{http_code}\n' http://localhost:8000/api/v1/account/profile/ \
      -b /tmp/peter-parker.cookies \
      | python3 -m json.tool  # check 29b
    ```
    - `-b` sends the session cookie.

    Expect `200` and peter's whole profile. Move his newest session's login 9 hours back:
    ```shell
    docker compose -p fast-api-clean-template exec db_pg psql -U postgres -d clean-example -P pager=off -x -c "UPDATE auth_sessions SET created_at = now() - interval '9 hours', expiration = now() + interval '4 minutes' WHERE id = (SELECT id FROM auth_sessions WHERE user_id = (SELECT id FROM users WHERE username = 'peter-parker') ORDER BY created_at DESC LIMIT 1) RETURNING *;"  # check 29c
    ```
    - `exec db_pg psql -U postgres -d clean-example` runs Postgres's shell in the database container, on the app's database; `-P pager=off` prints the whole answer at once, instead of stopping at `--More--`; `-x` prints each column on its own line.
    - The inner `SELECT`s find peter's newest session; `UPDATE … SET` moves its login 9 hours back and its idle limit 4 minutes ahead; `RETURNING *` prints the changed row.

    Expect `UPDATE 1` and the session, with `created_at` 9 hours ago and `expiration` 4 minutes from now (both in UTC). The same request as before:
    ```shell
    curl -sS -w '%{stderr}%{http_code}\n' http://localhost:8000/api/v1/account/profile/ \
      -b /tmp/peter-parker.cookies \
      | python3 -m json.tool  # check 29d
    ```
    Expect `401` and `{"code": "HTTP_401_UNAUTHORIZED", "message": "Not authenticated."}`.

30. **The CLI login gives a real and an unknown username the same answer, even for a password that breaks the rules.**

    **Why:** if the CLI answered a real username differently from an unknown one, it would list which usernames exist (SEC.D3.AT.J1.A3). The password rules come first, as in the HTTP login, so both get the rule. The two commands are side by side, with only the username changed.

    **Acts on:** `miles-morales` (real) and `miles-moralez` (nobody has it), with the 5-character password `short`.

    ```shell
    make cli args='-u miles-morales -p short users list --limit 2'  # check 30a
    ```
    - `make cli args='…'` runs the app's CLI inside the running `app` container; `-u … -p …` is the CLI's login; `users list --limit 2` would list 2 users if it succeeded.

    Expect `Password must be at least 12 characters long.`, no users, and `make` reporting `Error 1`. The unknown username:
    ```shell
    make cli args='-u miles-moralez -p short users list --limit 2'  # check 30b
    ```
    Expect exactly the same: `Password must be at least 12 characters long.` and `Error 1`.

31. **A line break sent in a username is refused, and no forged line reaches the log.**

    **Why:** a value with a line break in it, written to a log, could add a fake log line that misleads whoever investigates (SEC.D3.AT.J2.A2). A username refuses a line break, and the JSON log format would escape one anyway, so one event stays one line.

    **Acts on:** a login whose username ends in a line break and the text `FORGED-LINE`: 17 characters in all, inside the 20 allowed, so only the line break can be refused.

    ```shell
    curl -sS -w '%{stderr}%{http_code}\n' -X POST http://localhost:8000/api/v1/account/login/ \
      -H 'Content-Type: application/json' \
      -d '{"identifier": "peter\nFORGED-LINE", "password": "Wrong-Password-1"}' \
      | python3 -m json.tool  # check 31a
    ```
    - `\n` inside the JSON string is a line break once the app reads it.

    Expect `400` and `{"code": "HTTP_400_BAD_REQUEST", "message": "Username can only contain letters (A-Z, a-z), digits (0-9), dots (.), hyphens (-), and underscores (_)."}`. Then any log line that starts with the forged text:
    ```shell
    docker compose -p fast-api-clean-template logs --no-log-prefix app | grep -c '^FORGED-LINE'  # check 31b
    ```
    - `logs --no-log-prefix app` prints the `app` container's log; `grep -c '^…'` counts the lines that start with that text.

    Expect `0`.

32. **No code runs a shell command, and a line break sent to the app never adds a header to its answer.**

    **Why:** an attacker wants their input in a shell command, to run commands on the server, or in a response header, to split the response and add their own (SEC.D3.AT.J2.A3). ruff's rules S602 to S607 refuse any code that runs a shell command. The app's one redirect, `GET /`, always points to `/docs`, whatever the request says.

    **Acts on:** the app's code, then the redirect.

    From the project's root folder, on your computer, the six rules alone, reporting only:
    ```shell
    uv run ruff check --no-fix --select S602,S603,S604,S605,S606,S607 src/  # check 32a
    ```
    - `--no-fix` only reports: this project's ruff settings would otherwise rewrite files.
    - `--select S602,…` checks only those six rules; `src/` is the app's code.

    Expect `All checks passed!`. Then the redirect, with a line break and a header of the attacker's own in the query:
    ```shell
    curl -sS -D - -o /dev/null 'http://localhost:8000/?next=/home%0D%0AX-Injected:%20yes'  # check 32b
    ```
    - `%0D%0A` is a line break written into a URL; `X-Injected: yes` is the header an attacker would like added.
    - `-D -` prints the status line and the headers on the screen; `-o /dev/null` throws the body away.

    Expect `HTTP/1.1 307 Temporary Redirect`, `location: /docs`, and no header named `x-injected`.

33. **A flood from one address gets 429 past the request limit: oha's table shows `[200]` 30 or fewer, and `[429]` for the rest.**

    **Why:** one caller flooding the API would slow or shut out real users (SEC.D1.AT.J2.A1). Every route but the health probes counts towards `RATE_LIMIT_REQUESTS_PER_IP_PER_MINUTE` (30 here), like nginx's `limit_req`. One request at a time, so only the request limit can refuse. Run it last among the HTTP checks: for a minute afterwards, your address's requests are refused too.

    **Acts on:** the token route, `GET /api/v1/account/csrf-token/`, which changes nothing.

    ```shell
    docker run --rm --network host ghcr.io/hatoo/oha:1.17.0 --no-tui -n 40 -c 1 http://127.0.0.1:8000/api/v1/account/csrf-token/  # check 33
    ```
    - `docker run --rm --network host` runs oha's image once, able to reach the app on `127.0.0.1:8000`, and removes the container afterwards.
    - `--no-tui` prints a plain report at the end; `-n 40` sends 40 requests; `-c 1` sends them one at a time.

    Expect, in the "Status code distribution", a `[200]` line of 30 responses or fewer (fewer if your earlier requests fell in this minute) and a `[429]` line with the rest, 40 in all.

34. **The app refuses to start with a short secret, and in production with the `env.example` placeholder.**

    **Why:** a short or public secret lets anyone sign session tokens or start guessing passwords from a stolen database (SEC.D7.OP.J1.A3). Every program (the web app, the worker and the CLI) checks its settings as the very first thing it does, so a bad one stops it before it serves anyone. The CLI is the quickest to start, and `docker compose exec -e` hands it one setting changed, leaving the running stack alone.

    **Acts on:** the CLI, run once with a short `JWT_SECRET`, then once as production with the placeholder.

    ```shell
    docker compose -p fast-api-clean-template exec -e JWT_SECRET=too-short app python -m app.base.main.cli -u miles-morales -p 'WebSlingerHero1!' users list --limit 1  # check 34a
    ```
    - `exec -e JWT_SECRET=too-short app …` runs the command inside the `app` container, with that one setting changed for this command only.
    - `python -m app.base.main.cli` is the CLI; `-u … -p '…'` is its login, in single quotes so your shell leaves the `!` alone.

    Expect no users, and near the end of the error: `1 validation error for JwtEnvConfig`, then `SECRET`, then `String should have at least 32 characters`. The same command as production, with the placeholder from `env.example`, changing only the settings passed in:
    ```shell
    docker compose -p fast-api-clean-template exec -e ENVIRONMENT=production -e JWT_SECRET=REPLACE_THIS_WITH_YOUR_OWN_SECRET_JWT_SECRET_VALUE app python -m app.base.main.cli -u miles-morales -p 'WebSlingerHero1!' users list --limit 1  # check 34b
    ```
    Expect no users, and an error starting `Refusing to start with ENVIRONMENT=production, because these settings are only safe in development`, followed by a list that includes `- JWT_SECRET: still the env.example placeholder, which anyone can read`. The list's other lines are this laptop's development settings, such as `COOKIE_SECURE=false` and `CSRF_ENABLED=false`.

**Last clean-up, back to a fresh database.** Remove the four lines the quick checks added to `.secrets`, and the three D1's clean-up added; put back the old value of any you had before the checks (such as `EMAIL_USE_CONSOLE=false`). The quick checks added two accounts, so stop the stack and start it again, which starts a fresh, freshly seeded database for whatever you do next:

```shell
make down  # last clean-up a
```

- `make down` stops and removes the stack's containers.

```shell
make upd  # last clean-up b
```

- `make upd` writes a fresh `.env`, then starts the stack in the background; the seed script fills the new database.

Human checks end here.

## After this plan

- Add a line to `AGENTS.md` 6.1 describing the threat-model rows and the Threat column, if they become part of the template.
- Add plan 17's items to `docs/plans/0-production-readiness-roadmap.md` and the README checklist (`AGENTS.md` 6.3).
