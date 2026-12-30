# Privacy: Outside Services, Retention and a Breach Runbook

!!! sourcefiles "Relevant Source Files/Folders"
    - [`src/app/shared/outbound/adapters/smtp_email_sender.py`](../../../../src/app/shared/outbound/adapters/smtp_email_sender.py) — `SmtpEmailSender`, the one adapter that sends personal information outside the app
    - [`src/app/modules/notifications/core/common/events/handlers/`](../../../../src/app/modules/notifications/core/common/events/handlers/) — the emails users get, one handler each
    - [`src/app/base/inbound/http/errors/alerting.py`](../../../../src/app/base/inbound/http/errors/alerting.py) — what an alert email holds
    - [`src/app/base/main/cli/retention.py`](../../../../src/app/base/main/cli/retention.py) — `retention purge`, the clean-up command for cron
    - [`docker-compose.yml`](../../../../docker-compose.yml) — the log rotation on `app` and `worker`
    - [`docs/plans/17-security.md`](../../../plans/17-security.md) — the decisions behind this page (D5, Decisions 18, 69 and 80 to 82)

    > These links resolve when this page is opened as a raw `.md` file in an IDE like VS Code (cmd/ctrl-click follows them straight to the file) — they 404 in the browser here, since the rendered site doesn't serve the source tree itself. That's expected, not a bug.

This page is for whoever runs an app built on this template: what personal information leaves the app, how long it's kept, and what to do when someone gets in who shouldn't have. It follows South Africa's Protection of Personal Information Act (POPIA), section by section. **It is not legal advice:** you, the operator, are POPIA's *responsible party*, and you answer for your own deployment.

One word to watch: POPIA calls a service that processes data for you, such as your email provider, an *operator*. This page calls those **outside services**, and calls you the operator.

## Before you need it

Do these four things before you launch, not during a breach:

1. **Register on the Information Regulator's eServices portal.** Your organisation and its Information Officer must be registered there before a compromise can be reported (the Regulator's guide to reporting compromises: https://eservices.inforegulator.org.za/compromises/docs/guide.pdf).
2. **Sign a written contract with every outside service below** (POPIA s21), and know which country each one keeps your data in (s72: sending it abroad needs a legal basis, such as your provider's data processing agreement).
3. **Schedule `retention purge`** (see "How long data is kept" below).
4. **With Celery on, stop the outbox keeping a copy of every email** (see "How long data is kept" below).

## Outside services: what leaves the app

The template sends personal information to **two** outside services: **your email provider**, through SMTP, and, only with `STORAGE_BACKEND=aws`, `r2` or `s3-compatible`, **your object storage** (below). Email sends nothing until you configure it: in development, and whenever `EMAIL_USE_CONSOLE=true`, emails are written into the worker's log instead, and production refuses to start that way. There is no error-tracking service, no analytics and no other outside call.

What your email provider receives, by email:

- **Welcome:** the new user's email address and username.
- **Password reset:** the email address and a one-time link to reset the password (it works once, for 30 minutes by default).
- **Password changed:** the email address and when the password changed.
- **Account deleted:** the old email address, the username and when it was deleted.
- **Organization invitation:** the invitee's email address, the organization's name, the inviter's username, the role and when the invitation expires.
- **Membership export:** the user's email address, and a CSV file of every membership and invitation of theirs: ids, organization names, roles, inviters' usernames and dates.
- **Alert emails**, only when `ALERT_ENABLED=true`, to your own staff (`ALERT_TO_EMAILS`): an unhandled error's type and message, the request's method and path, the caller's IP address, and, when the caller was logged in, their username, id, email address and phone number.

What your object storage receives, only with `STORAGE_BACKEND=aws`, `r2` or `s3-compatible` (AWS S3, Cloudflare R2 or another S3 service; with the default `local`, files stay on your own server; see [File Storage](../infrastructure-services/file-storage.md)):

- **Every uploaded picture and document,** byte for byte, metadata included, so a phone photo can still say where it was taken (plan 12, Decisions 8 and 13).
- **Whose it is:** each file's key holds the owning user's or organization's id, and a private document keeps its cleaned file name, for the download.
- Deleting an account or an organization deletes its files there too, through the outbox (plan 12, Decision 18).

A fork that adds an outside service (error tracking, a hosted log store, an SMS provider) adds it to this list, with what it receives, and keeps it off until it's configured.

## How long data is kept

**Ended sessions and old rate-limit counts** are deleted by one CLI command, `retention purge`. Run it every night with cron; it logs in through `APP_CLI_USERNAME` and `APP_CLI_PASSWORD`, any active account. The schedule in its docstring, [`src/app/base/main/cli/retention.py`](../../../../src/app/base/main/cli/retention.py):

```
0 3 * * * cd /path/to/app && make cli args='retention purge'
```

- `0 3 * * *` is cron's "at minute 0 of hour 3, every day": 03:00 each night.
- `cd /path/to/app` moves to the project's folder; replace the path with yours.
- `make cli args='retention purge'` runs the command inside the running `app` container. It prints how many rows it deleted, as JSON, which cron keeps in its own log.

**Production logs** (the `app` and `worker` containers' output) are limited by Docker's own log rotation: a new file at 50 MB, the newest 10 kept, so at most 500 MB each. How many days that covers depends on traffic, so a busy app keeps fewer days.

**The outbox's copy of each email**, with Celery on: each email waits as a row in the `event_outbox` table until the worker passes it to Celery. By default the row is then kept, so you can look back at it in Adminer during development, which means it keeps the email's recipient address and contents (the list above) for ever. Account deletion clears the rows still waiting, but not the ones already passed on, nor its own confirmation email's. In production, set this in `.secrets`, so the worker deletes each row as soon as it has passed it on (plan 17, Decision 87; [`env.example`](../../../../env.example) has the setting):

```
CELERY_OUTBOX_RETAIN_AFTER_RELAY=false
```

**Not deleted automatically yet** (plan 17, Decision 69): expired invitations and deactivated accounts.

## When someone gets in: the runbook

POPIA s22 asks you to tell the Information Regulator and the people affected "as soon as reasonably possible", in writing. The Regulator's fact sheet adds that there's no threshold, so every compromise is reported, and that you report what you know before it's confirmed, then update the report (https://inforegulator.org.za/2025/08/19/fact-sheet-handling-of-security-compromises/).

### 1. Keep the evidence

Docker's log rotation deletes the oldest logs as new ones arrive, so copy them out first. From the project's folder:

```shell
docker compose -p fast-api-clean-template logs --no-log-prefix --timestamps app > logs/compromise-app.log
```

```shell
docker compose -p fast-api-clean-template logs --no-log-prefix --timestamps worker > logs/compromise-worker.log
```

- `-p fast-api-clean-template` names the stack: use your `APP_SERVICE_NAME`.
- `logs --no-log-prefix --timestamps app` prints the `app` container's whole kept log, each line with the time Docker received it, without the container's name in front.
- `> logs/compromise-app.log` writes it into a file instead of the screen. Copy these files somewhere safe, off the server.

### 2. Stop it

Fix what let them in, then throw them out:

- **Every session at once:** sessions live in the database, so deleting them logs everyone out, the intruder included. Users log in again.

    ```shell
    docker compose -p fast-api-clean-template exec db_pg psql -U postgres -d clean-example -c "DELETE FROM auth_sessions;"
    ```

    - `exec db_pg psql -U postgres -d clean-example` opens Postgres's shell in the database container: use your `POSTGRES_USER` and `POSTGRES_DB`.
    - `-c "…"` runs one statement; `DELETE FROM auth_sessions;` removes every session.
- **One account:** an admin deactivating it ends its sessions and stops its API keys at once.
- **A secret that leaked** (`JWT_SECRET`, `PASSWORD_PEPPER`, a database or SMTP password): replace it in `.secrets` and restart. Changing `PASSWORD_PEPPER` makes every stored password and every API key fail, since both are hashed with it, so every user must reset their password and make new keys.

### 3. Find who was affected

The template doesn't record who logged in or what an admin did (the admin record was deferred, Decision 69), so this step is judgement, not a query:

- **If the database, a dump or a backup was copied,** every account in it is affected.
- **If one account was taken over,** its owner is affected, and so is anyone whose data that account could reach, such as the other members of its organizations.
- **The logs** hold uvicorn's line for each request (the caller's address, the method, the path and the status), and, for an unhandled error, the logged-in user. Search the copies from step 1 by the time window and the intruder's IP address, if you know it.

To list the email addresses of the accounts you've decided are affected (here, every active one):

```shell
docker compose -p fast-api-clean-template exec db_pg psql -U postgres -d clean-example --csv -c "SELECT username, email FROM users WHERE is_active;" > logs/compromise-recipients.csv
```

- `--csv` prints the rows as CSV, with a header line, ready for an email tool.
- Narrow the `WHERE` to the accounts affected, for example `WHERE username IN ('first-user', 'second-user')`.

### 4. Tell the Information Regulator

Your Information Officer reports it through the eServices portal:

```
https://eservices.inforegulator.org.za/
```

The form asks what happened, how and when you told the people affected, and for **a copy of the notice you sent**, so save one.

### 5. Tell the people affected

Email each affected address, through your email provider's own bulk-sending tool, using the CSV from step 3. s22(5) says what the notice must contain, and each item below is one of its four parts:

```
Subject: A security problem affecting your [your app's name] account

On [date], we found that [what happened, in plain words].

What this could mean for you: [the possible consequences, for example: someone may have seen your email address and phone number].

What we have done: [the measures taken, for example: we logged everyone out and fixed the fault].

What you should do: [for example: reset your password, and be careful of emails asking for it].

Who was responsible: [if known; otherwise "we don't know yet"].

[Your Information Officer's name and contact details]
```

If the notice also goes on your website, the Regulator's fact sheet suggests keeping it up for thirty to ninety days.

**Your outside services must tell you, too:** POPIA s21(2) requires your email provider to tell you "immediately" if it is compromised. Its notice goes to the address on your account with them, so keep that address read.
