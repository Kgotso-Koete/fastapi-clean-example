# 11. User and Organization Search

> **Status: built, tested and human-checked; ready to commit as v0.22.0. Human checks 1 to 12 passed on 2026-12-22, and check 13, the re-check after the fixes they led to, on 2026-12-23. Steps 1 to 15 built (2026-12-22): search on Postgres, then on Elasticsearch, the index kept in step through the outbox, `search reindex`, and an Elasticsearch dashboard, on autopilot at the human maintainer's request; each step below records its RED, GREEN and checks. Decisions 16 to 23 were taken during the build. Next: the commit (v0.22.0).** The human checks all run once, at the end of the plan, before it is committed (the human maintainer, 2026-12-22). Researched and planned on 2026-12-21. Rewritten by the AI agent on autopilot, at the human maintainer's request, after the stories were approved and four decisions were taken (Decisions 1 to 4). The research behind it is in "How this plan was researched" below. Decisions 14 and 15 were taken by the human maintainer during the research. The stories and this plan are committed on their own, before the first RED (`AGENTS.md` Clause 13.3), and later commits update this plan with whatever the code teaches us.
>
> **Order of work** (Decision 3): the Postgres steps first (Steps 1 to 7), which give a complete search on Postgres alone with its own human checks, then the Elasticsearch steps (Steps 8 to 13), then the documentation (Step 14).

## Context

Almost every application built on this template needs a search box: an admin looking up an account, a member jumping to one of their organizations, and, the case that makes search hard, **search as you type**, where the answers narrow with every letter. Today the only way to find anything is the paged lists (`ListUsers`, `ListMyOrganizations`), which a person has to scroll.

This plan adds **text search over accounts and organizations** on the smallest viable infrastructure (`AGENTS.md` Clause 6.7). It works on **Postgres alone**, with Postgres's built-in text search, and a deployment can switch it to **Elasticsearch** with one setting. The two backends sit behind the same ports, the way domain events run inline by default or through Celery.

## User stories

The stories and where each one stands are in `docs/plans/user-stories/11-search-user-stories.md` (feature code `SCH`). That file is the source; this plan never copies it. In short:

- **D1** (SCH.D1.US.J1.A1): the rules for the search box, shared by both searches. Every word typed matches the start of a word, in any order; best match first; paged and capped; what may be typed.
- **D2** (SCH.D2.AD.J1.A1): an admin finds accounts by the first letters of a username or email address.
- **D3** (SCH.D3.OM.J1.A1, A2): a member finds their own organizations by name or description; an organization never shows up in a non-member's search.
- **D4** (SCH.D4.OP.J1.A1, A2 and SCH.D4.SY.J1.A1): the optional Elasticsearch backend, its rebuild command, and keeping its index in step.

### Story changes from the research (applied on 2026-12-21)

1. **SCH.D4.SY.J1.A1 no longer indexes memberships.** Decision 10 checks membership in Postgres at the moment of every search, so the index holds only what is typed against (usernames, email addresses, organization names and descriptions). "Every change to an account, organization or membership" becomes "every change to an account's username or email, or an organization's name or description".
2. **SCH.D1.US.J1.A1 drops "The search text is never logged"** (Decision 14).

---

## Decisions

Decisions 1 to 4 were taken by the human maintainer on 2026-12-21, one at a time (`AGENTS.md` Clause 6.6). Decisions 5 to 13 follow from the research and were taken by the AI agent on autopilot within those four; each says what it rests on, and any of them can be reopened. Decisions 14 and 15 were the human maintainer's, during the research, and Decision 16 theirs during the build.

1. **The feature code is `SCH`.** It is already in the stories file, its README entry and this plan, and it never changes.
2. **Search is built now**, straight after plan 17, into the modular monolith's units.
3. **This plan builds both backends:** the Postgres steps first, then the Elasticsearch steps. The human maintainer's words: "The whole point of plan 11 is to sort out search with the option to use postgres or elastic search."
4. **Search caps paging:** `limit` from 1 to 100 (default 20), and `offset + limit` at most 10,000. Anything outside is 422. The lists keep their own limits. Elasticsearch's own ceiling confirms the 10,000: `index.max_result_window` is "The maximum value of `from + size` for searches to this index. Defaults to `10000`" (https://www.elastic.co/docs/reference/elasticsearch/index-settings/index-modules#index-max-result-window), so both backends give the same answer to the same request. Ranking also gets dearer with every match: "Ranking can be expensive since it requires consulting the `tsvector` of each matching document" (https://www.postgresql.org/docs/18/textsearch-controls.html#TEXTSEARCH-RANKING).
5. **Postgres matches with `to_tsquery` and the `simple` configuration.**
   - Only `to_tsquery` can match the start of a word: "`*` can be attached to a lexeme to specify prefix matching", while `plainto_tsquery` and `websearch_to_tsquery` "will not recognize `tsquery` operators, weight labels, or prefix-match labels in its input" (https://www.postgresql.org/docs/18/textsearch-controls.html#TEXTSEARCH-PARSING-QUERIES).
   - `simple` doesn't stem: it works "by converting the input token to lower case and checking it against a file of stop words" (https://www.postgresql.org/docs/18/textsearch-dictionaries.html#TEXTSEARCH-SIMPLE-DICTIONARY). An English configuration would stem the typed prefix too: `to_tsquery('postgres:*')` becomes `'postgr':*` (https://www.postgresql.org/docs/18/datatype-textsearch.html#DATATYPE-TSQUERY). Names and usernames aren't prose.
   - Two production projects build the same query. Mastodon searches accounts with `to_tsquery('simple', …)` and `:*` (`app/models/concerns/account/search.rb`). Saleor's `prefix_search` turns each word into `word:*`, joins them with `&`, and runs them with `SearchQuery(parsed_query, search_type="raw", config="simple")` (`saleor/core/search.py`).
   - **Not stated by the documentation, so a test checks it (Step 3):** which stop-word file, if any, the built-in `simple` configuration uses.
6. **Only letters and digits reach either backend, on both sides.**
   - **The typed text:** `SearchQuery` keeps letters and digits and treats every other character as a space (an allow-list, as OWASP asks: "Define what the application accepts and reject values outside those rules", https://cheatsheetseries.owasp.org/cheatsheets/Input_Validation_Cheat_Sheet.html#allowlist-vs-denylist). The adapter builds `tok1:* & tok2:*` from those words and sends it as a bound parameter ("use parameterized queries for dynamic data values", https://cheatsheetseries.owasp.org/cheatsheets/SQL_Injection_Prevention_Cheat_Sheet.html#introduction). So `to_tsquery`, which "will generate a syntax error" on malformed input, never sees an operator. Mastodon and Saleor both remove a list of bad characters instead (a deny-list), and Saleor's list missed one: its commit of 2026-12-09 is "fix(search): crash when using a backslash (#20085)" (`saleor/core/search.py`, `_sanitize_word`). An allow-list can't miss a character, so this plan uses one.
   - **The stored text:** the indexed text goes through the same rule, `regexp_replace(<column>, '[^[:alnum:]]+', ' ', 'g')`, before `to_tsvector`. Then `charles.xavier@xmen.org` is the words `charles xavier xmen org`, and `tony-stark` is `tony stark`. The default parser would otherwise read an email address as one `email` token, and a hyphenated word "both as the entire word and as each component" (https://www.postgresql.org/docs/18/textsearch-parsers.html#TEXTSEARCH-DEFAULT-PARSER), and the documentation doesn't say whether an email's parts are searchable. This replaces the old plan's tokenization spike and its `pg_trgm` fallback.
   - **Checked by a test (Step 3):** that Python's "letter or digit" and Postgres's `[:alnum:]` agree on an accented name, `Zoë`.
7. **Postgres indexes are GIN expression indexes, with no new column.** "GIN indexes are the preferred text search index type" (https://www.postgresql.org/docs/18/textsearch-indexes.html#TEXTSEARCH-INDEXES). An expression index adds nothing to the original author's `users` table, and dropping it restores the table exactly (`AGENTS.md` Clause 10.1's removal test). A query uses it only if it repeats the expression with the same configuration ("only a query reference that uses the 2-argument version of `to_tsvector` with the same configuration name will use that index", https://www.postgresql.org/docs/18/textsearch-tables.html#TEXTSEARCH-TABLES-INDEX). So the expression is written once, in Python, and both the index and the adapter use it. Mastodon's `accounts` search index has been exactly this since 2017: an expression GIN index over weighted `to_tsvector('simple', …)` columns, created by `db/migrate/20170317193015_add_search_index_to_accounts.rb` and still in its schema. (Saleor and Zulip store the vector in a column instead, because their documents are built from several tables; ours come from one row each.)
   - The index is declared in a new mapping file beside the table's own, so the original author's `users` mapping is untouched, and `make migration` generates it (`AGENTS.md` Clause 7.7).
   - **To confirm at Step 3:** that Alembic's autogenerate renders this expression index. If it can't, the generator is extended (Clause 7.7(b)); a migration is never written by hand.
8. **Ranking and order.**
   - Accounts: the username weighs more than the email address (`setweight(…, 'A')` and `'B'`), ranked with `ts_rank`, then by `id`.
   - Organizations: the name is `'A'` and the description `'B'`. Default weights are "{0.1, 0.2, 0.4, 1.0}" for D, C, B, A (https://www.postgresql.org/docs/18/textsearch-controls.html#TEXTSEARCH-RANKING), but `ts_rank` "ranks vectors based on the frequency of their matching lexemes", so a description repeating a word could outrank a name. SCH.D3.OM.J1.A1 promises "a match in the name ranks above a match in the description", so the order is: name matches first, then `ts_rank`, then `id`.
9. **Elasticsearch matches every word as a prefix with edge n-grams, not `search_as_you_type`.**
   - `search_as_you_type` is queried with `bool_prefix`, and `match_bool_prefix` uses "a `term` query" for "each term except the last. The last term is used in a `prefix` query" (https://www.elastic.co/docs/reference/query-languages/query-dsl/query-dsl-match-bool-prefix-query). So `mid sun` would need `mid` spelt in full, which breaks SCH.D1.US.J1.A1.
   - Instead, each searchable field has an index-time analyzer: a `pattern_replace` character filter turning every non-letter, non-digit into a space (the rule in Decision 6; https://www.elastic.co/docs/reference/text-analysis/analysis-pattern-replace-charfilter), a whitespace tokenizer, `lowercase`, then an `edge_ngram` token filter, which "forms an n-gram of a specified length from the beginning of a token" (https://www.elastic.co/docs/reference/text-analysis/analysis-edgengram-tokenfilter). The search analyzer is the same without the n-grams: "It only makes sense to use the `edge_ngram` tokenizer at index time … At search time, just search for the terms the user has typed in" (https://www.elastic.co/docs/reference/text-analysis/analysis-edgengram-tokenizer). The query is a `match` with `operator: and` (https://www.elastic.co/docs/reference/query-languages/query-dsl/query-dsl-match-query), so every word must match.
   - `min_gram` is 2 (one-letter words are skipped, SCH.D1.US.J1.A1) and `max_gram` 20. "Search terms longer than the `max_gram` length may not match any indexed terms" (https://www.elastic.co/docs/reference/text-analysis/analysis-edgengram-tokenizer#max-gram-limits), so the search analyzer truncates each word to 20 letters. **A known difference, written down:** a typed word over 20 letters is matched on its first 20 on Elasticsearch and in full on Postgres. The shared tests use shorter words.
   - Organizations' name ranks above their description with a field boost, and the same "name matches first" rule as Decision 8.
10. **Elasticsearch returns ids; the rows come from Postgres.**
    - The index holds only the searchable text and the row's `id`. An Elasticsearch adapter asks for one page of ids, then loads those rows from Postgres with the same query the list uses, keeping Elasticsearch's order. Every field shown is as fresh as the list's, and nothing personal is copied into the index beyond the username and email. Mastodon also loads its search hits back from the database (`.objects` in `app/services/account_search_service.rb`).
    - **Organization search asks Postgres first** for the caller's accepted organization ids, then filters the Elasticsearch query to those ids with an `ids` query, which "returns documents based on their IDs" (https://www.elastic.co/docs/reference/query-languages/query-dsl/query-dsl-ids-query). Losing access therefore takes effect on the very next search, whatever the index holds (SCH.D3.OM.J1.A2, SCH.D4.SY.J1.A1). A member belongs to a handful of organizations, far below the 65,536 terms Elasticsearch allows in such a query (https://www.elastic.co/docs/reference/query-languages/query-dsl/query-dsl-terms-query).
    - Mastodon trusts its index's own filter instead. This plan doesn't, because an organization's existence is private (ORG.D1.US.J2.A1).
11. **Elasticsearch orders by score, then by a stored `id` field.** Without a tiebreaker, "your paged results could miss or duplicate hits", and the default one, "Lucene's internal doc IDs", "can be completely different across replicas" (https://www.elastic.co/docs/reference/elasticsearch/rest-apis/paginate-search-results#search-after). Each document stores its `id` as a `keyword` field, sorted ascending after `_score`, the same tiebreaker as Postgres.
12. **The index is kept in step through the transactional outbox,** reusing the template's event handlers in `"background"` mode, so a crash can't lose an update (SCH.D4.SY.J1.A1). Elasticsearch shows a change after its refresh, which "defaults to `1s`" (https://www.elastic.co/docs/reference/elasticsearch/index-settings/index-modules#index-refresh-interval); with the outbox's polling on top, a new row may take a few seconds to appear. Only changes to searchable text are sent. Step 11 lists every command that makes one, and adds a domain event where none exists yet.
    - **A handler carries only the row's id, and reads the row as it is now:** found, it writes that row's text to the index; gone, it deletes the document. So an update that arrives late, twice or out of order can't write stale text. All three reference projects keep their search data in step this way. Mastodon adds changed ids to a queue (`lib/chewy/strategy/mastodon.rb`) and a scheduled job re-imports those rows from the database (`app/workers/scheduler/indexing_scheduler.rb`). Zulip's trigger logs changed message ids to `fts_update_log`, and a background process rebuilds their search column (`puppet/zulip/files/postgresql/process_fts_updates`, since 2013). Saleor marks a changed row `search_index_dirty` and a task rebuilds it from the row (`saleor/product/search.py`, since 2022). Mastodon's queue sits outside the database transaction; the outbox doesn't, so a crash can't lose an update. The events that exist today are `UserRegisteredEvent` and `AccountDeletedEvent` (`src/app/base/core/common/events/`).
13. **The Elasticsearch tests run as `make test-docker search=elasticsearch`,** a narrower form of `make test-docker` like `unit=`, so `make test-docker` itself needs no Elasticsearch (SCH.D4.OP.J1.A1). `AGENTS.md` Clause 8.6's note lists exactly four test commands and the `unit=` switch. At Step 9 the AI agent proposes one line for that note, and the human maintainer decides (Clause 15.1).
14. **The search text may appear in the request log** (the human maintainer, 2026-12-21). SCH.D1.US.J1.A1's "The search text is never logged" is dropped: search text is at most personal information, which may be logged, and never a Secret (`AGENTS.md` Clause 11.2; `docs/plans/17-security.md`, Decision 18). The facts it was decided on: a search is a `GET` with the text in its URL (`?q=tony`). `docker-entrypoint.sh` (line 13) starts uvicorn without `--no-access-log`, and uvicorn's access log writes the path with its query string: it logs `get_path_with_query_string(self.scope)`, which appends `"?"` and the query string with nothing removed (https://github.com/encode/uvicorn/blob/master/uvicorn/protocols/utils.py, and `protocols/http/httptools_impl.py`). It writes only when the `uvicorn.access` logger has a handler (`self.access_log = self.access_logger.hasHandlers()`). Whether this app's logging set-up gives it one wasn't checked, since the answer no longer matters. OWASP's Logging Cheat Sheet lists "sensitive query parameter values" among what "should usually not be recorded directly in the logs" (https://cheatsheetseries.owasp.org/cheatsheets/Logging_Cheat_Sheet.html#data-to-exclude); search text isn't sensitive in that sense here. Rejected: stripping every query string from the access log (it loses paging and sorting for every route), and searching by `POST` (a CSRF token on every keystroke, against the convention that reads are `GET`).
15. **When Elasticsearch can't be reached, search answers 503 "search is unavailable" and logs the connection error** (the human maintainer, 2026-12-21). The same fail-closed answer login gives when the abuse-limit store is down (`docs/plans/17-security.md`, D1 research point 7). An outage is plain to the operator and the person searching, and each request has one code path; the lists still work meanwhile. Rejected: Mastodon's silent fallback to Postgres (`from_elasticsearch` rescues connection errors and returns nil, then `results ||= from_database`), which can hide an outage for days and change answers between requests (Decision 9's known difference).
16. **Alembic is upgraded to 1.20.1 so it stops seeing a false change in the search indexes** (the human maintainer, 2026-12-22). At Step 5, `make migration` reported the unchanged `ix_users_search` as changed and generated a drop-and-recreate of it: Alembic compared what Postgres prints back (`'simple'::regconfig`, `username::text`) with what SQLAlchemy writes (`CAST('simple' AS REGCONFIG)`), which mean the same but read differently. The project pinned Alembic 1.20.0; 1.20.1 fixed "autogenerate would detect an unchanged PostgreSQL expression-based index as modified when the expression included type casts" (https://alembic.sqlalchemy.org/en/latest/changelog.html#change-c4c54eb98c238611fb7145fc8e292a10). The bad generated file was deleted, not edited (`AGENTS.md` Clause 7.7(b)). It worked: with 1.20.1, `make migration` detected only the new `ix_organizations_search`, and no change to `ix_users_search`.
17. **The bundled Elasticsearch container runs with its password on and plain HTTP inside the Docker network; an Elasticsearch on another machine is reached over `https://`** (the human maintainer, 2026-12-22). The container takes `ELASTIC_PASSWORD` from `.secrets` and publishes its port only on `127.0.0.1`, the way the template's Postgres and Redis work: their traffic stays inside Docker's private network on one machine, where reading it already means owning the machine. `ELASTICSEARCH_URL` accepts `https://…` for a hosted Elasticsearch, whose certificate the client trusts like any public site's; the wiki page says a remote Elasticsearch needs it. Security stays on (turning it off "is not recommended"), and HTTPS on the HTTP layer stays at its default, off (https://www.elastic.co/docs/reference/elasticsearch/configuration-reference/security-settings). Rejected: HTTPS inside the bundled container too (its self-made certificate would need a shared volume and a CA setting, for little gain on one machine), and security off (no password, against SCH.D4.OP.J1.A1 and the documentation).
18. **Elasticsearch learns of changes through a domain event for each kind of change, and one index handler per unit** (the human maintainer, 2026-12-22). Changing a username or email, and creating, changing or deleting an organization (deleted along with its last owner's account too) raised no event, so a copy in the index could go stale until the next rebuild. The commands that make those changes, all from plans 9 and 10, raise new events; each unit's handler runs in the background through the outbox, carries only the id and re-reads the row (Decision 12), and does nothing when the backend is Postgres. The cost, accepted: on a Postgres-only deployment each such change writes one outbox row that a do-nothing handler clears. Rejected: SQLAlchemy "after flush" hooks on the tables (hidden from the commands, and blind to bulk SQL deletes), and a scheduled full rebuild instead of live updates (stale for minutes, and against SCH.D4.SY.J1.A1).
19. **Base subscribes its own handlers through two lists of its own, `BASE_WEB_SUBSCRIPTIONS` and `BASE_CLI_SUBSCRIPTIONS`, beside `BASE_NEEDS` in `src/app/base/main/modules.py`** (the human maintainer, 2026-12-22). Base isn't a unit, and the event registries (the web app's in `CoreProvider`, the CLI's in its provider, both from plans 3 and 16) collected only the units' lists, so base's account-index handler had nowhere to subscribe. The registries merge base's lists in front of the units'. Each unit still indexes its own data. Rejected: a new "search" unit owning both handlers (a module depending on another module's events, and Organizations' indexing moved away from it), and subscribing the account handler in an existing unit (a hidden link; deregistering that unit would silently stop account indexing).
20. **`search reindex` reaches each unit's index through a port base owns, which each unit lists in its `module.py` (`SEARCH_INDEX_REBUILDERS`), as account deletion does** (the human maintainer, 2026-12-22). The CLI is base's and base may not import a module, yet the one command must rebuild Organizations' index too, or an operator switching to Elasticsearch gets empty organization searches after a "successful" rebuild. Base's command, behind an admin login, rebuilds base's accounts index, then each unit's, and prints what each wrote. The `Unit` protocol grows by one name. Rejected: a "reindex requested" event each unit subscribes to (a command disguised as an event, with no per-index report), and one CLI command per unit (a new slot anyway, and two commands where the story promises one).
21. **The index adapters raise when Elasticsearch fails, and the dispatcher's inline path logs a `"background"` handler's failure instead of failing the request** (the human maintainer, 2026-12-22, on review of Step 11). Step 11 first had the adapters log and never raise, which switched off the worker's own retry (`dispatch_event_handler_task`: 3 retries, 10 seconds apart), so a few seconds' outage left the index stale until a rebuild, with nobody told. Raising alone would turn a saved edit into a 500 with Celery off, where the handler runs inside the request, after the commit; every background handler already had that gap (an email server failure did the same to a saved sign-up). Now: with Celery on, the worker retries; with Celery off, `HybridEventDispatcher` logs the failed background handler by name, and the request answers as the saved change deserves. `"sync"` handlers still fail the request. Rejected: keeping log-and-never-raise (no retry, no signal), and raising alone (a 500 after a saved change on the default, smallest deployment).
22. **The roadmap's Row-Level Security item is corrected in one sentence** (the human maintainer, 2026-12-22). It said RLS "still comes before search and file storage"; search was built first, without it. Now it says so, that organization search checks memberships in Postgres at every search, and that RLS still comes before file storage. The rest of the item is unchanged (`AGENTS.md` Clause 10.4). Rejected: leaving it (a false statement for plan 12 to start from), and rewriting the whole item (rewording correct text about parked work).
23. **An Elasticsearch dashboard, Elasticvue, in development only** (the human maintainer asked for one on 2026-12-22, lightweight, well supported and good in the browser, optional, opened through `OPEN_DASHBOARDS`, with its own port setting and a default; the AI agent chose the tool from the official sources below). Elasticvue is MIT-licensed, its latest release is v2.0.2 (16 December 2026, Docker tag `2.0.2`), and "**Elasticsearch** 7, 8 and 9 are fully supported" (https://github.com/cars10/elasticvue#supported-versions). One container, pre-configured through `ELASTICVUE_CLUSTERS` (https://github.com/cars10/elasticvue#docker). It runs in the browser and calls Elasticsearch directly, so the bundled container allows exactly its origin (`http.cors.enabled`, `http.cors.allow-origin`; https://github.com/cars10/elasticvue#elasticsearch-configuration), never `*`, which Elastic calls "a security risk" (https://www.elastic.co/docs/reference/elasticsearch/configuration-reference/networking-settings). The stored development password is "readable by everyone who can open elasticvue" (its README), which here is this machine only. Rejected: Kibana (Elastic's own, but a second heavy service, and needs its own service account with security on), Cerebro (its releases say nothing of Elasticsearch 8 or 9), elasticsearch-head (its README stops at Elasticsearch 7), and Dejavu (supports 9 since 3.9.0, but a data browser rather than an index and alias view).
24. **Elasticsearch's data lives in a named volume, so the index survives a recreate** (the human maintainer, 2026-12-22, on the human checks' open item 2). Without one, every `make upd` (`--force-recreate`) or deploy started Elasticsearch empty, and search answered 503 until someone ran `search reindex`. Elastic's production guide: "You should use a volume bound to `/usr/share/elasticsearch/data`", because "The data of your Elasticsearch node won't be lost if the container is deleted" (https://www.elastic.co/docs/deploy-manage/deploy/self-managed/install-elasticsearch-docker-prod#always-bind-data-volumes). `search reindex` is still run once at the start and after a database restore. This changes Step 9's "No volume". Not stated by the docs, so checked by hand: that a named volume needs none of the ownership steps the guide gives for host folders (uid 1000, gid 0), and what a changed `ELASTICSEARCH_PASSWORD` does to an existing volume. Rejected: rebuilding automatically at start-up (more moving parts, and searches still fail until it finishes), and documenting "reindex after every deploy" (easy to forget, with a full search outage).
25. **The two Postgres search adapters that query through SQLAlchemy are named `SqlaUserSearch` and `SqlaOrganizationSearch`; the two do-nothing index adapters stay `PostgresAccountSearchIndex` and `PostgresOrganizationSearchIndex`** (the human maintainer, 2026-12-22, on asking why `postgres_user_search.py` broke the `sqla_` convention). Every database adapter here is named after the library it talks through (`SqlaUserReader` and the rest), and plan 17's own default-and-upgrade pair is `SqlaRateLimitStore` and `RedisRateLimitStore`. The AI agent had named the search pair after `SEARCH_BACKEND`'s values without raising it, an exception only the human maintainer may make (AGENTS.md Clause 6.10(c)). The do-nothing index adapters don't use SQLAlchemy at all; they rely on Postgres keeping its own index, so `Postgres…` says what they do. Rejected: keeping all four names as a recorded exception (a second naming style beside the first), and renaming all four to `Sqla…` (two would claim to use SQLAlchemy when they don't). Done 2026-12-23: the human maintainer renamed the two files with `mv` (they had never been committed, so `git mv` refused), then the class names and imports were updated; `make check` 1283 passed; `make test-docker` 1774 passed, 32 skipped (`logs/plan11-rename-test-docker.log`). Rejected: an `include_object` rule in `env.py` that skips comparing expression indexes, which would also hide a real change to a search expression.

---

## Design

### Who may search what

- **Accounts:** admins only, by username and email address, with the same rule as `ListUsers` (`CanManageRole`, `target_role=UserRole.USER`, `src/app/base/core/queries/list_users.py`). The response is the users list's shape, `{users, total, limit, offset}` (`ListUsersQm`), with its fields.
- **Organizations:** the caller's own accepted memberships only, with the same scope as `ListMyOrganizations`, by name and description. The response is that list's shape, `{organizations, total, limit, offset}` (`ListMyOrganizationsQm`). There is no directory of every organization, for anyone.

### `SearchQuery`, a value object

`src/app/base/core/common/value_objects/search_query.py`, in base beside `Description`, so Organizations can use it too (it already depends on base). It enforces SCH.D1.US.J1.A1's rules and is the only thing an adapter is given:

- 2 to 100 characters after trimming, else `BusinessTypeError` (400)
- letters and digits kept; every other character is a space (Decision 6)
- at most 5 words, and at least one of 2 letters or more; one-letter words are dropped
- exposes the words, never the raw text

### Paging

A small HTTP dependency in base, `src/app/base/inbound/http/search_pagination.py`, reads `limit` (1 to 100, default 20) and `offset` (0 or more), refuses `offset + limit` over 10,000 with a 422, and gives back the existing `OffsetPaginationParams`. Both search routes use it (Decision 4).

### Ports and adapters

Query side, one port per unit, one method each:

```python
# src/app/base/core/queries/ports/user_search.py
class UserSearch(Protocol):
    @abstractmethod
    async def search_users(self, query: SearchQuery, *, pagination: OffsetPaginationParams) -> ListUsersQm: ...


# src/app/modules/organizations/core/queries/ports/organization_search.py
class OrganizationSearch(Protocol):
    @abstractmethod
    async def search_for_user(
        self, user_id: UserId, query: SearchQuery, *, pagination: OffsetPaginationParams
    ) -> ListMyOrganizationsQm: ...
```

The ports return the lists' own query models, so a search can never return a field its list doesn't. They name no Postgres or Elasticsearch type: words in, a page of rows out. That keeps the port fit for both backends (Decision 3).

- **Postgres** (default, no new infrastructure): `SqlaUserSearch` in `src/app/base/outbound/adapters/`, `SqlaOrganizationSearch` in `src/app/modules/organizations/outbound/adapters/` (Decisions 5 to 8; named `Postgres…` until Decision 25).
- **Elasticsearch** (optional): `ElasticsearchUserSearch` and `ElasticsearchOrganizationSearch` beside them (Decisions 9 to 11), sharing one client and the index definitions in `src/app/base/outbound/search_elasticsearch/`.
- The web provider of each unit binds one or the other, chosen by `SEARCH_BACKEND`, the way the email sender is chosen today.

### Routes

Each search sits next to the list it narrows, in its own unit's router, so neither unit reaches into the other:

```
GET /api/v1/users/search/?q=ton&limit=10&offset=0            SearchUsers            (ADMIN and above)
GET /api/v1/organizations/search/?q=ave&limit=10&offset=0    SearchMyOrganizations  (any logged-in user)
```

A missing `q` is 422 (FastAPI); a `q` that breaks `SearchQuery`'s rules is 400. Neither router has a `GET` route with an id in the second place, so `search` can't be read as an id. Search is a `GET`, so it needs no CSRF token. The general request limit (300 a minute per IP address) applies as to every route.

### Elasticsearch, when switched on

- `SEARCH_BACKEND`: `postgres` (default) or `elasticsearch`; anything else stops the app at start-up. `ELASTICSEARCH_URL`, `ELASTICSEARCH_USERNAME` and `ELASTICSEARCH_PASSWORD` (the password in `.secrets`). Each has a loader test (`AGENTS.md` Clause 8.3).
- Compose service `elasticsearch` under its own `search` profile, bound to `127.0.0.1`, with fallback defaults on every interpolation (Clause 7.9). The image is `docker.elastic.co/elasticsearch/elasticsearch:<version>`, pinned to an exact version when the step is built (9.6.0 is the "Latest" tag the documentation shows today, https://www.elastic.co/docs/deploy-manage/deploy/self-managed/install-elasticsearch-docker-basic).
- **To confirm at Step 9 from the documentation, not assumed:**
  - how a single-node container takes its `elastic` password from the environment, and with what TLS setting for local use (the basic Docker page prints a generated password and uses a CA certificate, but doesn't say how to set one)
  - the memory to give it: the documentation's example runs with `-m 1GB`, its test example sets `ES_JAVA_OPTS="-Xms1g -Xmx1g"`, and it says "We do not recommend using `ES_JAVA_OPTS` in production" (https://www.elastic.co/docs/deploy-manage/deploy/self-managed/install-elasticsearch-docker-prod#manually-set-the-heap-size)
  - whether a development machine must raise `vm.max_map_count` to `1048576`, which the production page says "must be set" (#set-vm-max-map-count on that page); if so, the wiki page says how
- The Python client is the `elasticsearch` package with `AsyncElasticsearch` (https://www.elastic.co/docs/reference/elasticsearch/clients/python). Its major version must match the server's ("first upgrade Elasticsearch, then upgrade the Python client", #compatibility on that page). The human maintainer installs it and it is pinned with `==` (Clause 7.8). **To confirm at install:** whether the async client needs an extra (`elasticsearch[async]`); the client page doesn't say.
- `make cli args="search reindex"` (an admin login first) rebuilds both indexes from Postgres. It builds a new index and moves an alias to it, so it is safe to run twice or while searches are answered (SCH.D4.OP.J1.A2). **To research at Step 12:** Elasticsearch's alias documentation, which this plan hasn't read yet.

### Deliberately out of scope

- **Typo tolerance** (`tomy` finding `tony`). Elasticsearch can do it; Postgres would need `pg_trgm`.
- **Highlighting** the matched letters.
- **Searching an organization's members,** and any future resource. Both can reuse `SearchQuery` and the port shape.
- **Search on the public API** (`/public`). API keys are per-user, and nothing has asked for it.
- **A "search everything" route.** Each resource has its own authorized search, so a scope can't be forgotten for one of them.
- **Keyset (cursor) pagination.** Offset paging matches the rest of the template, and Decision 4 caps its depth.

---

## Proposed Changes

Each step lists the tests written first (RED) and the production files written second (GREEN). Every test carries the `story` marker of the story it proves (`AGENTS.md` Clause 6.3).

### Search on Postgres (D1 to D3)

**Step 1: `SearchQuery`** (SCH.D1.US.J1.A1)
- Test: `tests/base/unit/core/common/value_objects/test_search_query.py`: trims; refuses blank, under-2 and over-100 characters; keeps letters and digits and splits on everything else (`tony-stark`, `charles.xavier@xmen.org`, `'); DROP TABLE users;--`); drops one-letter words and refuses text with no word of 2 or more; caps at 5 words; keeps an accented letter (`Zoë`).
- Production: `search_query.py`.
- **Done 2026-12-21.** RED: `uv run pytest tests/base/unit/core/common/value_objects/test_search_query.py -v` failed with `ModuleNotFoundError: No module named 'app.base.core.common.value_objects.search_query'`. GREEN: the same command, 25 passed (`SCH.D1.US.J1.A1: 25/25 (BU)`); then `make check`, 1188 passed (`logs/plan11-step1-check.log`). Words are lowercased in `SearchQuery` (both backends compare lowercase words), and the 5-word cap counts words after one-letter words are dropped.

**Step 2: search paging** (SCH.D1.US.J1.A1)
- Test: `tests/base/unit/inbound/http/test_search_pagination.py`: default 20; 1 and 100 accepted; 0 and 101 refused; `offset + limit` of 10,000 accepted and 10,001 refused, each with 422.
- Production: `src/app/base/inbound/http/search_pagination.py`, a route dependency (`Depends(search_pagination)`) returning `OffsetPaginationParams`. Beside base's other shared HTTP helpers (`csv_download.py`), not in a new `common/` folder as first planned (Clause 6.10). `limit` and `offset` are checked by FastAPI's `Query(ge=…, le=…)`; the cross-field rule raises `RequestValidationError`, so every paging refusal is the same 422 shape, pointing at `offset`.
- **Done 2026-12-21.** RED: `uv run pytest tests/base/unit/inbound/http/test_search_pagination.py -v` failed with `ModuleNotFoundError: No module named 'app.base.inbound.http.search_pagination'`. GREEN: the same command, 9 passed (`SCH.D1.US.J1.A1: 9/9 (BU)`); then `make check`, 1197 passed (`logs/plan11-step2-check.log`).

**Step 3: account search on Postgres** (SCH.D2.AD.J1.A1, SCH.D1.US.J1.A1)
- Test: `tests/base/integration/with_infra/outbound/test_postgres_user_search.py`: `ton` finds `tony-stark`; `par pet` finds `peter-parker`; `xmen` finds the three `@xmen.org` accounts; a username match ranks above an email-only match; ties ordered by `id`; `total` right on every page; no match is an empty page; the same accounts and fields as `list_users`; `simple`'s stop words, if any, don't hide a seeded name; `Zoë` found by `zo` (Decision 6).
- Production: the port `user_search.py`; the search expression and its index in a new `src/app/base/outbound/persistence_sqla/mappings/user_search_index.py`; `PostgresUserSearch`; then the migration, generated by the human maintainer with `make migration msg="add the account search index"` and read by the agent (Decision 7).
- **Done 2026-12-21.** The human maintainer ran `make migration msg="add the account search index"`: Alembic's autogenerate rendered the expression index exactly (`versions/2026-12-21_234928_add_the_account_search_index.py`, revision `935b0f1d66da`), so the generator needs no extension (Decision 7's check), and the stairway test passed 14 of 14, which also proves every function in the expression is allowed in an index. The adapter's test lives in `tests/base/integration/with_infra/outbound/adapters/`, beside the other adapter tests. RED: `make test-docker-file path=tests/base/integration/with_infra/outbound/adapters/test_postgres_user_search.py` failed with `ModuleNotFoundError: No module named 'app.base.core.queries.ports.user_search'`. GREEN: the same command, 8 passed (`SCH.D2.AD.J1.A1: 8/8 (BI)`, `logs/plan11-step3-green.log`); then `make check`, 1197 passed (`logs/plan11-step3-check.log`). What the code taught:
  - SQLAlchemy compiles `to_tsvector` and `to_tsquery` only once its Postgres dialect is imported, so the expression casts `'simple'` to the dialect's `REGCONFIG` type, which both imports it and says what the string is.
  - SQLAlchemy can't find the index's table through the nested expression, so the index is attached with `users_table.append_constraint(...)`.
  - Each word is quoted in the tsquery (`'tony':*`), as Mastodon does, so a character Postgres's parser ignores drops the word instead of raising a syntax error.
  - The built-in `simple` configuration drops no stop words: `the` finds `the-hulk` (the check Decision 5 asked for).
  - Usernames and email addresses are ASCII only, so the accented-name check (`Zoë`) moves to Step 5, where organization descriptions allow any letters.

**Step 4: `SearchUsers` and its route** (SCH.D2.AD.J1.A1)
- Test: unit `tests/base/unit/core/queries/test_search_users.py` (a USER is refused before the port is called; the request reaches the port unchanged). Integration `tests/base/integration/with_infra/inbound/http/test_search_users_route.py`: 200 for an ADMIN; 401 not logged in; 403 for a USER, whatever `q` is; 400 for `a`; 422 for no `q`, `limit=101` and `offset=9991&limit=10`; `'); DROP TABLE users;--` is a 200 or 400, never a 500.
- Production: `src/app/base/core/queries/search_users.py`, `src/app/base/inbound/http/users/search_users.py`, one `include_router` line in the users router, the binding in the web provider.
- **Done 2026-12-22.** The route test lives in `tests/base/integration/with_infra/users/test_search_users.py`, beside the users list's.
  - Use case. RED: `uv run pytest tests/base/unit/core/queries/test_search_users.py -v` failed with `ModuleNotFoundError: No module named 'app.base.core.queries.search_users'`. GREEN: the same command, 6 passed.
  - Route. RED: `make test-docker-file path=tests/base/integration/with_infra/users/test_search_users.py` failed with every request answered 404 (the route not yet mounted). GREEN: the same command, 9 passed (`logs/plan11-step4-route-green.log`).
  - `make check`, 1203 passed (`logs/plan11-step4-check.log`), after refreshing the cookie app's OpenAPI snapshot with its documented generator (`uv run python -m tests.base.characterisation.main.test_openapi_snapshots`); the diff was the new route only.
  - The end-of-step `make test-docker`, run once for Steps 3 and 4 (Step 3 ended at the migration pause): 1668 passed, 12 skipped, and the 14 migration tests passed (`logs/plan11-step4-test-docker.log`). Counts: `SCH.D1.US.J1.A1: 34/34 (BU), 9/9 (BI)`, `SCH.D2.AD.J1.A1: 6/6 (BU), 17/17 (BI)`.
  - `CoreProvider` gained two bindings, appended (`UserSearch` → `PostgresUserSearch`, and `SearchUsers`); Step 10 chooses the adapter by `SEARCH_BACKEND`.

**Step 5: organization search on Postgres** (SCH.D3.OM.J1.A1, SCH.D3.OM.J1.A2)
- Test: `tests/modules/organizations/integration/with_infra/outbound/test_postgres_organization_search.py`: `ave` finds the Avengers; `da bu` the Daily Bugle; `heroes` the Avengers and the Defenders; a name match ranks above a description match; only accepted memberships; an outsider, a pending invitee, an expired invitee and a platform admin in no organization each get an empty page for an exact name and for words from a description; a member who leaves, and one who is removed, stop finding it at once.
- Production: the port `organization_search.py`; the expression and index in `src/app/modules/organizations/outbound/persistence_sqla/mappings/organization_search_index.py`; `PostgresOrganizationSearch`; the migration (`make migration msg="add the organization search index"`).
- **Done 2026-12-22.** The migration: the first `make migration` also generated a needless drop-and-recreate of the unchanged `ix_users_search`, so its file was deleted and, after Alembic went to 1.20.1 (Decision 16; `uv add alembic==1.20.1`), the human maintainer ran `make migration msg="add the organization search index"` again: only `ix_organizations_search` was created (`versions/2026-12-22_005241_add_the_organization_search_index.py`, revision `a0300b7af5c4`), and the stairway test passed 15 of 15. The test lives in `tests/modules/organizations/integration/with_infra/test_postgres_organization_search.py`, the module's flat test folder. RED: `make test-docker-file path=tests/modules/organizations/integration/with_infra/test_postgres_organization_search.py` failed with `ModuleNotFoundError: No module named 'app.modules.organizations.core.queries.ports.organization_search'`. GREEN: the same command, 15 passed (`SCH.D3.OM.J1.A1: 6/6 (BI)`, `SCH.D3.OM.J1.A2: 9/9 (BI)`, `logs/plan11-step5-green.log`); account search's 8 still pass after the tidy-up; `make check`, 1203 passed (`logs/plan11-step5-check.log`). What the code taught:
  - The accented-name check passed on the test stack's `postgres:18-alpine`: Python's `isalnum()` and Postgres's `[:alnum:]` agree that `ë` is a letter, so `zoë` finds "Led by Zoë." (Decision 6 holds).
  - The search-expression pieces both units need (`SEARCH_CONFIG`, the letters-and-digits rule, the weighting, `prefix_tsquery_text`) moved into `src/app/base/outbound/persistence_sqla/text_search.py`, so Organizations doesn't import from base's users files.
  - Organizations' `TABLE_MAPPINGS` gained `map_organization_search_index`; the unit test pinning that list (`tests/base/unit/main/test_modules.py`) was updated deliberately.
  - The first draft of the "first letters of a name" test assumed `ave` finds only the Avengers, but in its scene the Fan Club's description holds "avengers", so it matches too, after the name match. The test was corrected; the behaviour is the stories'.

**Step 6: `SearchMyOrganizations` and its route** (SCH.D3.OM.J1.A1, SCH.D3.OM.J1.A2)
- Test: unit `tests/modules/organizations/unit/core/queries/test_search_my_organizations.py`; integration `…/inbound/http/test_search_my_organizations_route.py` (200; 401; 400; 422 as in Step 4). One journey test walks invite, accept, find it by search, get removed, no longer find it (`AGENTS.md` Clause 8.5(c)).
- Production: `search_my_organizations.py`, its route, one `include_router` line, the binding.
- **Built 2026-12-22.** The route test lives in `tests/modules/organizations/integration/with_infra/test_search_my_organizations.py`.
  - Use case. RED: `uv run pytest tests/modules/organizations/unit/core/queries/test_search_my_organizations.py -v` failed with `ModuleNotFoundError: No module named 'app.modules.organizations.core.queries.search_my_organizations'`. GREEN: the same command, 3 passed.
  - Route and journey. RED: `make test-docker-file path=tests/modules/organizations/integration/with_infra/test_search_my_organizations.py` failed with 405: before the route existed, `/organizations/search/` matched only the PATCH and DELETE routes on `/{organization_id}/`. GREEN: the same command, 9 passed, the journey test included (invited, nothing found while pending, accepted, found, removed, nothing found) (`logs/plan11-step6-route-green.log`).
  - `make check`, 1206 passed (`logs/plan11-step6-check.log`), after refreshing the cookie app's OpenAPI snapshot with its generator; the diff was the two new search routes only.
  - The two bindings are appended to `OrganizationsWebProvider` only: search stays off the public API.
  - The end-of-step `make test-docker`, run once for Steps 5 and 6: 1695 passed, 12 skipped, and the 15 migration tests passed (`logs/plan11-step6-test-docker.log`). Counts: `SCH.D1.US.J1.A1: 34/34 (BU), 14/14 (BI)`, `SCH.D2.AD.J1.A1: 6/6 (BU), 17/17 (BI)`, `SCH.D3.OM.J1.A1: 3/3 (BU), 8/8 (BI)`, `SCH.D3.OM.J1.A2: 3/3 (BU), 12/12 (BI)`, copied into the stories file.

**Step 7: end of the Postgres half.** `make check`, then `make test-docker` (done with Step 6's run). Its human checks wait for the end of the plan, with D4's: the human maintainer runs every check once, before the commit (2026-12-22). No new seed data: the seeded accounts, organizations, descriptions and invitations already cover every check.

### Search on Elasticsearch (D4)

**Step 8: `SearchSettings`** (SCH.D4.OP.J1.A1)
- Test: `tests/base/unit/main/config/test_loader.py` gains `test_load_search_settings_reads_env_vars`; a unit test that an unknown `SEARCH_BACKEND` stops start-up.
- Production: `SearchSettings` in `src/app/base/main/config/settings.py` and its loader; `env.example` (`SEARCH_BACKEND=postgres`).
- **Done 2026-12-22.** `SearchSettings` holds only `BACKEND` for now (a `Literal`, like `RATE_LIMIT_STORE`); the Elasticsearch connection settings arrive with the client that reads them, in Step 10 (Clause 8.3(a)). The tests are in `tests/base/unit/main/config/test_settings.py` (default, the two accepted values, three refused ones) and `test_loader.py` (`test_load_search_settings_reads_env_vars`). RED: `uv run pytest tests/base/unit/main/config/test_settings.py tests/base/unit/main/config/test_loader.py -q` failed with `ImportError: cannot import name 'SearchSettings'` and `cannot import name 'load_search_settings'`. GREEN: the same command, `SCH.D4.OP.J1.A1: 7/7 (BU)`; then `make check`, 1213 passed (`logs/plan11-step8-check.log`). The app reads the setting from Step 10, where it chooses the adapters, and that is where the start-up refusal is proven end to end.

**Step 9: the Elasticsearch service and its test run** (SCH.D4.OP.J1.A1)
- The facts marked "to confirm at Step 9" above are read from the documentation first.
- **Read 2026-12-22:**
  - **Memory:** the single-node example runs with `-m 1GB`, and "Use the `-m` flag to set a memory limit for the container. This removes the need to manually set the JVM size" (https://www.elastic.co/docs/deploy-manage/deploy/self-managed/install-elasticsearch-docker-basic). `ES_JAVA_OPTS` "overrides all other JVM options. We do not recommend using `ES_JAVA_OPTS` in production" (…/install-elasticsearch-docker-prod). So: a 1 GB memory limit, no `ES_JAVA_OPTS`.
  - **`vm.max_map_count`:** with `discovery.type=single-node`, a node evades the bootstrap checks, which is "useful for configuring a single node to be reachable via HTTP for testing purposes without triggering production mode"; in development mode "any bootstrap checks that fail appear as warnings in the Elasticsearch log" (https://www.elastic.co/docs/deploy-manage/deploy/self-managed/bootstrap-checks). So a development machine needn't change a kernel setting; a production node "must" set it to `1048576` (…/install-elasticsearch-docker-prod), which the wiki page says.
  - **The password:** set from the environment, `ELASTIC_PASSWORD`, "at least 6 characters long, alphanumeric" (https://www.elastic.co/docs/deploy-manage/deploy/self-managed/install-elasticsearch-docker-compose). Security is on by default (`xpack.security.enabled` "Defaults to `true`"; turning it off "is not recommended"), and HTTPS on the HTTP layer is off unless set (`xpack.security.http.ssl.enabled`: "The default is `false`") (https://www.elastic.co/docs/reference/elasticsearch/configuration-reference/security-settings). Whether to run it with HTTPS is Decision 17.
  - **The image:** `docker.elastic.co/elasticsearch/elasticsearch:9.6.0`, the documentation's current version, pinned exactly ("Pin your deployments to a specific version").
- Production: the `elasticsearch` Compose service under the `search` profile; the `search=elasticsearch` switch on `make test-docker` (Decision 13), which starts it in the throwaway stack and runs the search tests with `SEARCH_BACKEND=elasticsearch`; a test pinning its `127.0.0.1` binding, like plan 17's.
- **Done 2026-12-22.**
  - Tests: `tests/base/unit/main/test_makefile_search_backend.py` (`make -n`, like `test_makefile_test_paths.py`: the default run starts no Elasticsearch; `search=elasticsearch` starts it, runs only the search test files with `SEARCH_BACKEND=elasticsearch`, and leaves out the migration tests; any other value is refused), and `test_elasticsearchs_port_is_found` in `test_docker_compose_ports.py` (the existing test then checks its `127.0.0.1`). RED: `uv run pytest tests/base/unit/main/test_makefile_search_backend.py tests/base/unit/main/test_docker_compose_ports.py -v`, 4 failed for the missing switch and port. GREEN: the same command, `SCH.D4.OP.J1.A1: 5/5 (BU)` (the default-run test pins existing behaviour, so it passed from the start); then `make check`, 1218 passed (`logs/plan11-step9-check.log`).
  - Production: the `elasticsearch` service in `docker-compose.yml` (image `9.6.0`, `discovery.type=single-node`, security on with `ELASTIC_PASSWORD=${ELASTICSEARCH_PASSWORD:-elasticdev}`, HTTPS off, `mem_limit: 1g`, a health check, `127.0.0.1:${ELASTICSEARCH_PORT:-9200}:9200`, profile `search`); no published port in `docker-compose.test.yml`; `ELASTICSEARCH_PORT` and a placeholder `ELASTICSEARCH_PASSWORD` in `env.example`; the `search` profile added by `scripts/makefile/docker_env.sh` and `local_env.sh` when `SEARCH_BACKEND=elasticsearch` (untested, like plan 17's profile lines there); the `search=` switch in the `Makefile`, on `test-docker-app` and `test-docker-file`.
  - The container was proved to start: `make test-docker-file path=tests/base/integration/with_infra/users/test_search_users.py search=elasticsearch` waited for it to report healthy, through a health check that logs in as `elastic` over plain HTTP, then 9 passed (`logs/plan11-step9-elasticsearch-boot.log`). So security is on, HTTPS is off, and the password reaches it (Decision 17).
  - Still to do: the one line Decision 13 promised for `AGENTS.md` Clause 8.6's note, for the human maintainer to decide.

**Step 10: the Elasticsearch adapters** (SCH.D2.AD.J1.A1, SCH.D3.OM.J1.A1, A2, SCH.D4.OP.J1.A1)
- Test: Steps 3 and 5's adapter tests become one shared set that runs against whichever backend `SEARCH_BACKEND` names, so "the same search tests pass on both backends". Elasticsearch-only: an organization deleted from Postgres but still in the index is never shown; with Elasticsearch unreachable, both routes answer 503 and the connection error is logged (Decision 15).
- Production: the client and index definitions (analyzers, `id` keyword, Decision 9) in `src/app/base/outbound/search_elasticsearch/`; `ElasticsearchUserSearch`; `ElasticsearchOrganizationSearch` (Decision 10); the bindings choose by `SEARCH_BACKEND`.
- **Built 2026-12-22**, in four TDD cycles. The client package went in first: `uv add "elasticsearch[async]>=9,<10"` (the human maintainer), then pinned `elasticsearch[async]==9.6.2` (Clause 7.8); it brought `aiohttp` and its helpers, and changed nothing already installed.
  - **10a, the connection settings.** `ElasticsearchSettings` (`URL`, default `http://elasticsearch:9200`; `USERNAME`, default `elastic`; `PASSWORD`, the same `ELASTICSEARCH_PASSWORD` the container reads; `REQUEST_TIMEOUT_S`, default 5, above 0), `test_load_elasticsearch_settings_reads_env_vars`, and `env.example`. RED: `cannot import name 'ElasticsearchSettings'`; GREEN: `SCH.D4.OP.J1.A1: 11/11 (BU)`.
  - **10c, account search on Elasticsearch** (10b, the index code, came in with it). Step 3's test became `tests/base/integration/with_infra/outbound/adapters/test_user_search_adapters.py`, one set for both backends through a fixture that copies the accounts into a fresh index on Elasticsearch, plus two Elasticsearch-only tests (an account gone from Postgres is never shown; an unreachable Elasticsearch is a `ReaderError`, the routes' 503). RED: `make test-docker-file path=… search=elasticsearch` failed with `No module named 'app.base.outbound.adapters.elasticsearch_user_search'`. GREEN: 10 passed on Elasticsearch, 8 passed and 2 skipped on Postgres. New: `search_elasticsearch/client.py`, `index.py` (the analyzers, `IndexSpec`, `create_index`, which builds a new index and moves its alias in one request), `accounts_index.py` (`index_all_accounts`), `adapters/elasticsearch_user_search.py`.
  - **10d, organization search on Elasticsearch.** Step 5's test became `tests/modules/organizations/integration/with_infra/test_organization_search_adapters.py` the same way, plus one Elasticsearch-only test (an organization gone from Postgres is never shown). RED: `No module named '…elasticsearch_organization_search'`. GREEN: 16 passed on Elasticsearch (the accented `Zoë` included), 15 passed and 1 skipped on Postgres. New: `modules/organizations/outbound/search_elasticsearch/organizations_index.py`, `adapters/elasticsearch_organization_search.py`; a name match gets a fixed bonus of 1000, so it always comes first.
  - **10e, choosing by `SEARCH_BACKEND`.** Tests `tests/base/unit/main/ioc/test_search.py` and `tests/modules/organizations/unit/main/ioc/test_organization_search_binding.py`. RED: `No module named 'app.base.main.ioc.search'` and `'app.base.outbound.search_backend'`. GREEN: `SCH.D4.OP.J1.A1: 5/5 (BU)`. Account search's two bindings moved out of `CoreProvider` (Step 4's lines, so it is back to its committed state) into a new `SearchProvider` in `src/app/base/main/ioc/search.py`, like `PasswordResetProvider`: the backend, one Elasticsearch client per process (closed at shutdown), and `UserSearch`. A module may not import base's settings, so `SearchProvider` also hands out `SearchBackend` (`src/app/base/outbound/search_backend.py`), which `OrganizationsWebProvider` reads to choose `OrganizationSearch`. `make_app` loads both settings classes into the container.
  - What the code taught: the client factory takes plain values, because outbound may not import `main` (the import contracts caught it); the bindings snapshot (`test_container_bindings.py`) and Organizations' provider test needed the new settings and stand-ins, and now also pin the four search bindings; the two route test files copy their rows into the index on Elasticsearch through small test helpers (`tests/base/integration/with_infra/search_index.py`, `tests/modules/organizations/integration/with_infra/search_index.py`).
  - `make check`, 1231 passed (`logs/plan11-step10e-check.log`). `make test-docker search=elasticsearch`: 44 passed, every search test against Elasticsearch, routes included (`SCH.D1.US.J1.A1: 14/14`, `SCH.D2.AD.J1.A1: 19/19`, `SCH.D3.OM.J1.A1: 8/8`, `SCH.D3.OM.J1.A2: 13/13` (BI); `logs/plan11-step10-test-docker-elasticsearch.log`). The end-of-step `make test-docker` on Postgres: 1716 passed, 19 skipped (the Elasticsearch-only tests among them), and the 15 migration tests passed (`logs/plan11-step10-test-docker.log`). Coverage reads 93%, down from 95%, because the Elasticsearch adapters run only under `search=elasticsearch`, which takes no coverage.

**Step 11: keeping the index in step** (SCH.D4.SY.J1.A1)
- First, list every command that changes a username, an email, an organization's name or description, or deletes an account or organization (sign-up, admin create, CLI create, own and admin profile edits, organization create, edit and delete, and organizations deleted with an account), and the event each raises. Add an event where none exists.
- Test: unit tests for each index handler; an integration test that creating, renaming and deleting reach the index through the outbox.
- Production: the handlers, in `"background"` mode, each carrying only an id and re-reading the row (Decision 12); any missing events; their subscriptions in each unit's `module.py`, only when `SEARCH_BACKEND=elasticsearch`.
- **Built 2026-12-22**, after Decisions 18 and 19.
  - **The list.** Sign-up, admin create and CLI create already raised `UserRegisteredEvent`, and deleting my account `AccountDeletedEvent`. Nothing was raised by the two profile edits, by creating, updating or deleting an organization, or by the organizations deleted with their last Owner's account.
  - **11a, account profile edits.** `UserProfileUpdatedEvent` (the id only), raised by `UpdateOwnProfile` and `UpdateUserProfile` when something changed, staged before the flush and dispatched after the commit. RED: `No module named 'app.base.core.common.events.user_profile_updated'`; GREEN: `SCH.D4.SY.J1.A1: 4/4 (BU)`; `make check` 1235 passed.
  - **11b, organizations.** `OrganizationCreatedEvent`, `OrganizationUpdatedEvent` and `OrganizationDeletedEvent`, raised by the three commands (update and delete gained a clock). RED: `No module named '…organization_created'` (and the other two); GREEN: `SCH.D4.SY.J1.A1: 3/3 (BU)`. Then the account-deletion path: base's `AccountDeletionParticipant.delete_sole_owned_items` now returns the events for what it deleted, and `DeleteMyAccount` stages and dispatches them with its own, since the commit is its (a participant that staged them itself would lose them with Celery off, where only `dispatch()` runs handlers). RED: the participant's event missing from what was staged; GREEN: 6 passed. Organizations' participant deletes with `RETURNING id` and returns one `OrganizationDeletedEvent` per deleted row. RED: `__init__() takes 2 positional arguments but 3 were given`; GREEN: `make test-docker-file path=tests/modules/organizations/integration/with_infra/test_sqla_account_deletion_participant.py`, 2 passed. `make check` 1239 passed.
  - **11c, the handlers.** One per unit, `"background"`: `SyncAccountSearchIndex` (base, `src/app/base/core/common/events/handlers/`) and `SyncOrganizationSearchIndex` (Organizations), each calling one port method, `AccountSearchIndex.sync_account(user_id)` and `OrganizationSearchIndex.sync_organization(organization_id)`, for every kind of change. Two adapters each: `PostgresAccountSearchIndex` and `PostgresOrganizationSearchIndex` do nothing, since Postgres keeps its own index with the row; `ElasticsearchAccountSearchIndex` and `ElasticsearchOrganizationSearchIndex` re-read the row and write its document, or delete it when the row is gone. The bulk rebuild and the one-row sync share each index's document builder. REDs: `No module named …handlers` and `…elasticsearch_account_search_index` (and the organization ones); GREENs: handlers 4/4 and 4/4 (BU); adapters on Elasticsearch 14 passed (accounts) and 19 passed (organizations), on Postgres 10 passed, 4 skipped and 16 passed, 3 skipped.
  - **An Elasticsearch error during a sync was first logged, not raised**, so a saved edit never turned into an error. Reviewed by the human maintainer at the end of the plan: that also switched off the worker's own retry, so it became Decision 21. The adapters now log and raise `StorageError`; `HybridEventDispatcher`'s inline path (Celery off) logs a failed `"background"` handler by name and carries on. RED: `uv run pytest tests/base/unit/outbound/adapters/test_hybrid_event_dispatcher.py -q`, 1 failed (the handler's `ConnectionError` reached the caller); the adapters' tests, now "an unreachable Elasticsearch during a sync is a `StorageError`", `DID NOT RAISE StorageError` on `make test-docker-file … search=elasticsearch`. GREEN: 12 passed; 14 and 19 passed on Elasticsearch; `make check` 1272 passed. The same change helps every background handler: with Celery off, a saved sign-up no longer answers 500 when the email server is down.
  - **11d, the wiring.** Subscriptions are fixed lists read when the code loads, so they can't depend on `SEARCH_BACKEND`, as the step first said: the handlers are always subscribed, and the port behind them is chosen by `SEARCH_BACKEND` (Decision 18's accepted cost). Base's `BASE_WEB_SUBSCRIPTIONS` (the three account events) and `BASE_CLI_SUBSCRIPTIONS` (sign-up only; the CLI neither edits profiles nor deletes accounts) go in front of the units' lists (Decision 19); Organizations subscribes its three. `SearchProvider` split in two: `SearchBackendProvider` (the backend, the client, the account index and its handler), shared by the web app, the CLI and the worker, and `SearchProvider` (account search itself), the web app's alone. The worker and CLI containers load the two search settings; Organizations' web and worker providers bind its index and handler. RED: 12 failures in `test_container_bindings.py` (`NoFactoryError` for the new bindings, and both registries missing the new subscriptions) and in the two binding tests; GREEN: 166 passed. Two existing tests changed on purpose: the units' web subscriptions pin, and "an entrypoint built without modules subscribes no handlers", which now expects base's own. `make check` 1263 passed.
  - **11e, two journey tests** through the real routes, with Celery off so the handler runs inline: an admin renames an account and search finds the new name (`tests/base/integration/with_infra/users/test_search_index_sync.py`); an owner creates, then renames, an organization and search finds it each time (`tests/modules/organizations/integration/with_infra/test_search_index_sync.py`). Written after the pieces they walk, so they passed at their first run: a net over pieces each built test-first, with no mutation check (AGENTS.md Clause 8.2(b)).
  - `make test-docker search=elasticsearch`: 53 passed (`SCH.D4.SY.J1.A1: 9/9 (BI)`; `logs/plan11-step11-test-docker-elasticsearch.log`).

**Step 12: `search reindex`** (SCH.D4.OP.J1.A2)
- Research first: Elasticsearch's alias documentation.
- **Read 2026-12-22** (official documentation, beside each fact):
  - Several alias actions in one request are applied as one: "You can use the aliases API to perform multiple actions in a single atomic operation", and with `must_exist` on a `remove`, a failing action means none are applied. https://www.elastic.co/docs/manage-data/data-store/aliases (sections "Multiple actions" and "Make the action list fail as a whole").
  - An alias pointing at one index writes to it: "If an index alias points to one index and `is_write_index` isn't set, the index automatically acts as the write index", which the sync handler (Step 11) relies on. Same page, section "Write index".
  - `remove_index` deletes an index in the same request, "so the deletion and the alias changes are applied together", and every `remove_index` runs before any `add` or `remove`. https://www.elastic.co/docs/api/elasticsearch/operation/operation-indices-update-aliases (section "Description").
  - **Not stated:** the docs name "reindex data without downtime" as a use of aliases but give no recipe. So the order below is this plan's, and its test checks it: the alias keeps answering from the old index while the new one is filled.
- **What the reading changed.** Step 10's `create_index` moves the alias onto the new index *before* it is filled; fine for a test's empty index, but a rebuild of a live index would answer empty searches meanwhile. The rebuild instead makes the new index under its own name, fills it, refreshes it, then in one request deletes the old index (`remove_index`) and points the alias at the new one (`add`).
- **A known gap, accepted:** a change synced while the copy runs is written to the old index (the alias's) and is missing from the new one if Postgres was read before it. Search never shows wrong rows (Decision 10), and running the rebuild again repairs it.
- Test: CLI tests: refused without an admin login; rebuilds both indexes from Postgres; running it twice leaves the same documents; searches answer throughout.
- Production: the CLI command.
- **Built 2026-12-22**, after Decision 20.
  - **12a, the use case.** `RebuildSearchIndexes` (`src/app/base/core/commands/rebuild_search_indexes.py`): an admin login (`CanManageRole`, target USER, as for account search), then each `SearchIndexRebuilder` in order, returning a `RebuiltIndex(index, documents)` for each; the port and `SearchIndexRebuilders` in `src/app/base/core/commands/ports/search_index_rebuilder.py`. RED: `No module named '…search_index_rebuilder'`; GREEN: `SCH.D4.OP.J1.A2: 3/3 (BU)`.
  - **12b, the rebuild.** `rebuild_index(client, spec, fill)` in `search_elasticsearch/index.py`, in the order the reading above settled; `index_all_accounts` and `index_all_organizations` now write into a named index and return their count. Rebuilders: `ElasticsearchAccountsIndexRebuilder` (base) and `ElasticsearchOrganizationsIndexRebuilder` (Organizations). Tests: `tests/base/integration/with_infra/outbound/search_elasticsearch/test_search_index_rebuild.py` (searches answer from the old index while the new one is filled; the alias ends on one index and the old one is gone; a first rebuild needs no index; the accounts rebuilder copies every account and running it twice leaves the same documents) and `tests/modules/organizations/integration/with_infra/test_search_organizations_index_rebuilder.py`. RED: `No module named '…elasticsearch_accounts_index_rebuilder'` (and the organizations one); GREEN: 5 passed and 1 passed, on Elasticsearch.
  - **12c, the wiring and the command.** `SEARCH_INDEX_REBUILDERS` on the `Unit` protocol (Organizations lists its rebuilder; shared and Notifications none), collected by `collect_search_index_rebuilders`; `SearchReindexProvider` (CLI only) gives `SearchIndexRebuilders`, base's first then each unit's, and an empty list on Postgres; `OrganizationsCliProvider` binds Organizations' rebuilder; `search reindex` in `src/app/base/main/cli/search.py` prints `{"backend": …, "rebuilt": [{"index": …, "documents": …}]}`. Tests: `tests/base/integration/with_infra/cli/test_search_reindex.py` (on Elasticsearch, both indexes with their counts; on Postgres, `"rebuilt": []`; a plain user refused; a wrong password refused) and new rows in `test_container_bindings.py`. RED: `NoFactoryError` (4 bindings) and `No such command 'search'`; GREEN: 3 passed and 1 skipped on each backend. Two pins changed on purpose: the CLI's command tree (`test_cli_commands.py`) and the units' CLI providers (`test_modules.py`). `make check` 1270 passed.
- What the code taught: `create_index` stays, for tests that start from an empty index, but nothing rebuilds a live index with it.

**Step 13: end of the Elasticsearch half.** `make check`, `make test-docker`, `make test-docker search=elasticsearch`, then the human checks for D4.
- **Run 2026-12-22.** The first full `make test-docker` after Step 11 had 2 failures, both outbox-row counts that base's own index subscription changed on purpose: deleting my account now leaves two outbox rows (the index sync, then the confirmation), and the app without Notifications leaves one (the index sync, still no email). Both tests changed, with comments saying why; each file then passed. After Step 12: `make check` 1270 passed; `make test-docker search=elasticsearch` 62 passed, 1 skipped (`logs/plan11-step13-test-docker-elasticsearch.log`); `make test-docker` 1763 passed, 30 skipped (the Elasticsearch-only tests), and the 15 migration tests passed (`logs/plan11-step13-test-docker.log`). Coverage 92%.
- The D4 human checks (8 to 12) are now exact, and run with the rest at the end.
- **After Decision 21 and the review of the human checks:** `make check` 1272 passed; `make test-docker` 1765 passed, 30 skipped, and the 15 migration tests passed (`logs/plan11-final-test-docker.log`).

**Human checks, run by the human maintainer on 2026-12-22:** all 12 pass. What the run turned up:
- **Fixed in the checks:** check 4's "on neither page twice" (unclear); a first `make upd` after `make down` can stop with `db_pg … is unhealthy` while Postgres sets up its empty database (every such `make upd` now says to run it again); check 10's dashboard Expect (it now says what the screen shows: Yellow with 2 unassigned shards, and 5 indices in the summary counting Elasticsearch's hidden ones); check 12 promised a restart loop, but the app container exited once (now it promises only that the app never serves).
- **Open, for the human maintainer:**
  1. `make cli args="search reindex"` prints `Unclosed connector` (aiohttp) as it exits: the CLI closes its shared resources in a second event loop, after the command's own, so the Elasticsearch client can't close its connection cleanly. **Fixed 2026-12-22** (the human maintainer chose to fix it before the commit): `CliSearchBackendProvider` (`src/app/base/main/ioc/search.py`), used by `get_cli_providers()`, opens the client per command (REQUEST scope), so it closes in the command's own loop; the web app and the worker keep one per process. Tests in `tests/base/unit/main/ioc/test_search.py`. RED: `cannot import name 'CliSearchBackendProvider'`; GREEN: 7 passed; `make check` 1279 passed; the reindex CLI tests on Elasticsearch, 3 passed, 1 skipped. To confirm by hand: check 10's `search reindex` ends with its JSON and no `Unclosed connector`.
  2. The bundled Elasticsearch has no volume, so every recreate (`make upd`, a deploy) empties the index until `search reindex` runs. **Fixed 2026-12-22, Decision 24:** the named volume `elasticsearch_data` at `/usr/share/elasticsearch/data`. Test: `tests/base/unit/main/test_docker_compose_elasticsearch_volume.py` (RED: neither the mount nor the declaration; GREEN: 2 passed). `make check` 1281 passed; `make test-docker search=elasticsearch` 62 passed, 1 skipped, so Elasticsearch writes to a named volume with no ownership steps (`logs/plan11-open2-test-docker-elasticsearch.log`). The human checks: check 8 now removes the volume before its 503 proof, and check 10 recreates the stack and still finds Golden City Council with no reindex. Still not stated by the docs: what a changed `ELASTICSEARCH_PASSWORD` does to an existing volume; the search wiki page says to remove the volume and reindex after changing it.
  3. The app container reported `exited with code 0` after the failed seed in check 12, though `docker-entrypoint.sh` runs under `set -e` and the seed raised. **Investigated 2026-12-22** (the human maintainer chose to before the commit): `tests/base/unit/main/test_docker_entrypoint.py` runs the script with stand-ins for `alembic`, `python` and `uvicorn`, and a failing seed ends it with a failure code before uvicorn starts. It passed at its first run, pinning how the original author's script already behaves, and stays as a guard. So the `0` came from Docker's side, most likely how `make logs` reports a container under `restart: on-failure`; check 12 now runs `make ps`, which shows `Restarting (1)` or `Exited (0)`, to settle it. Not settled by hand: check 13 replaced running check 12 again, so that `make ps` hasn't been run. What the story needs, the app never serving with a mistyped backend, was seen on 2026-12-22.

**Check 13, run by the human maintainer on 2026-12-23:** passes, on every step. A cold `make down` then `make upd` came up first time, on Elasticsearch and on Postgres, with `db_pg` healthy in about 7 seconds (13.2, 13.11). `search reindex` printed `{"backend": "elasticsearch", "rebuilt": [15 accounts, 4 organizations]}` and nothing after it (13.4). After `make upd` recreated every container, miles's search for `ton` answered 200 with tony-stark alone, with no reindex in between (13.9). Open items 1, 2 and 4 are closed.
  4. Postgres's health check (`docker-compose.yml`, the original author's: 5 tries, 2 seconds apart) can give up before a fresh database is ready. **Fixed 2026-12-22** (the human maintainer approved changing the original author's file for this): `retries` 5 to 30, about a minute; nothing else changed, and a ready database still passes at the first probe. Compose "waits for healthchecks to pass on dependencies marked with `service_healthy`" (https://docs.docker.com/reference/compose-file/workload-spec/#depends_on). Test: `tests/base/unit/main/test_docker_compose_db_healthcheck.py` (RED: `retries: 30` missing; GREEN: passed). `make check` 1283 passed (after the entrypoint test's command was written as literals, for ruff's S603).

### Documentation

**Step 14:** a wiki page on search: both backends, how to switch, the few-seconds delay on Elasticsearch, the memory it needs, and how to add search to a new resource with `SearchQuery` and a port. Mark the roadmap item done in `docs/plans/0-production-readiness-roadmap.md` and its line in `README.md` (`AGENTS.md` Clause 12.9). A `CHANGELOG.md` entry.
- **Written 2026-12-22:** `docs/wiki/content/infrastructure-services/search.md` (and its line in `mkdocs.yml`), the roadmap item and its README line marked done, and the `CHANGELOG.md` entry for v0.22.0.

**Step 15: an Elasticsearch dashboard** (SCH.D4.OP.J1.A3; Decision 23). Added at the human maintainer's request after Step 14.
- **Built 2026-12-22.** `docker-compose.yml`: the `elasticvue` service (`cars10/elasticvue:2.0.2`, profile `search-development`, port `127.0.0.1:${ELASTICVUE_PORT:-8082}:8080`, the bundled cluster in `ELASTICVUE_CLUSTERS`, after Elasticsearch is healthy), and two CORS lines on `elasticsearch`. `scripts/makefile/docker_env.sh` and `local_env.sh`: the `search-development` profile when `SEARCH_BACKEND=elasticsearch` and `ENVIRONMENT=development`. `Makefile`: `elasticvue` in `DASHBOARDS`, `ELASTICVUE_PORT` read like the other ports, its URL. `env.example`: `ELASTICVUE_PORT=8082`, and `elasticvue` in `OPEN_DASHBOARDS` and its key. Docs: the README's dashboard list, the search wiki page, and the profiles table in `deployment-environments.md` (which also gained Step 9's `search` profile).
- Tests: `test_elasticvues_port_is_found` in `tests/base/unit/main/test_docker_compose_ports.py` (RED: the port wasn't published; GREEN: 4 passed), and `tests/base/unit/main/test_makefile_dashboards.py` (`make -n open-dashboards OPEN_DASHBOARDS=elasticvue` opens port 8082, or the port `ELASTICVUE_PORT` names; RED: "Unknown dashboard 'elasticvue'"; GREEN: 2 passed). The profile lines are untested, like the other profile lines; human check 10 covers them. `make check` 1275 passed. `docker compose --profile search --profile search-development config` reads the service and the CORS lines as intended. `make test-docker search=elasticsearch`: 62 passed, 1 skipped, so Elasticsearch still starts with the CORS settings (`logs/plan11-step15-test-docker-elasticsearch.log`).
- **Not stated by the docs, so checked by hand:** that the container serves on 8080 (they only show `docker run -p 8080:8080`); human check 10 opens it.
- `make test-docker`: 1766 passed, 32 skipped (the two Makefile tests skip in the Docker image, which has no `make`), and the 15 migration tests passed (`logs/plan11-step15-test-docker.log`).
- **A gap from Step 9, found while answering the human maintainer: the test stack took `SEARCH_BACKEND` from `.secrets`.** During human checks 8 to 11 `.secrets` says `elasticsearch`, so a plain `make test-docker` would have aimed the tests at an Elasticsearch that run never starts. `docker-compose.test.yml` now pins `SEARCH_BACKEND: "postgres"` on `app` and `worker`, as it already pins `EMAIL_USE_CONSOLE`; `search=elasticsearch` still wins, because `docker compose run -e` beats a service's `environment:`, which beats its `env_file:` (https://docs.docker.com/compose/how-tos/environment-variables/envvars-precedence/). Test: `tests/base/unit/main/test_docker_compose_test_settings.py`. RED: the pin missing on both; GREEN: 2 passed; `make check` 1277 passed; `make test-docker search=elasticsearch` 62 passed, 1 skipped, the same as before, so the Elasticsearch-only tests still ran on Elasticsearch (`logs/plan11-step15b-test-docker-elasticsearch.log`). The end-of-step `make test-docker`: 1768 passed, 32 skipped, and the 15 migration tests passed (`logs/plan11-step15b-test-docker.log`).

---

## File Summary

**New**
- `src/app/base/core/common/value_objects/search_query.py`: the search box's rules
- `src/app/base/inbound/http/search_pagination.py`: the paging caps
- `src/app/base/core/queries/ports/user_search.py`, `src/app/base/core/queries/search_users.py`, `src/app/base/inbound/http/users/search_users.py`
- `src/app/base/outbound/persistence_sqla/mappings/user_search_index.py`, `src/app/base/outbound/adapters/sqla_user_search.py`, `src/app/base/outbound/adapters/elasticsearch_user_search.py`
- `src/app/base/outbound/search_elasticsearch/`: the client and index definitions
- `src/app/modules/organizations/core/queries/ports/organization_search.py`, `…/core/queries/search_my_organizations.py`, `…/inbound/http/private_api/search_my_organizations.py`
- `src/app/modules/organizations/outbound/persistence_sqla/mappings/organization_search_index.py`, `…/outbound/adapters/sqla_organization_search.py`, `…/outbound/adapters/elasticsearch_organization_search.py`
- the index handlers and any missing events (Step 11); the `search reindex` CLI command (Step 12)
- two generated migrations; a wiki page

**Touched, additively**
- the users and organizations routers (one `include_router` line each); each unit's web provider (the bindings); each unit's `module.py` (the index subscriptions)
- `src/app/base/main/config/settings.py` and its loader (`SearchSettings`); `env.example`; `docker-compose.yml` (the `elasticsearch` service); `Makefile` (`search=elasticsearch`)
- the roadmap, `README.md`, `CHANGELOG.md`

## Verification Plan

- **`make check`:** format, lint, the import contracts (search ports on the query side; `core` never imports the Elasticsearch client), mypy, unit tests.
- **`make test-docker`:** every test on the default Postgres backend, with no Elasticsearch.
- **`make test-docker search=elasticsearch`:** the shared search tests and the Elasticsearch-only ones, with Elasticsearch in the throwaway stack (Decision 13).
- **Human checks:** below, all run once, together, at the end of the plan (the human maintainer, 2026-12-22). Before they were handed over, two independent reviewers checked them against the code and AGENTS.md Article 9, and each finding was confirmed before it was fixed.

---

## How this plan was researched

On 2026-12-21, on autopilot, at the human maintainer's request. Each fact above is cited beside the decision it supports.

- **Official documentation:** PostgreSQL 18's text search chapters (the version in `docker-compose.yml`): parsers, controlling text search, tables and indexes, dictionaries, the `tsquery` type, index types. Elasticsearch's current documentation: index settings, pagination, `search_as_you_type`, `match_bool_prefix`, `match`, `ids`, `terms`, edge n-grams, the `pattern_replace` character filter, the standard tokenizer, sorting, Docker installation, the Python client.
- **OWASP** (`AGENTS.md` Clause 11.3): Input Validation, SQL Injection Prevention, Query Parameterization, Logging, Denial of Service, Authorization and REST Security cheat sheets. None speaks of search or result-page sizes directly; what applies is cited above.
- **Reference code,** downloaded into the git-ignored `ai_research/11-search/` on 2026-12-21 and read there (`AGENTS.md` Clause 6.11). All three are operators: they run this code in production themselves (Clause 6.11(f)).
  - **Mastodon** (https://github.com/mastodon/mastodon, Ruby; a social network run on thousands of servers): Postgres search by default, Elasticsearch switched on by `ES_ENABLED`, the closest match to this plan. Its account search index dates from 2017. Read: `app/models/concerns/account/search.rb`, `app/services/account_search_service.rb`, `app/services/search_service.rb`, `app/chewy/accounts_index.rb`, `config/initializers/chewy.rb`, `lib/chewy/strategy/mastodon.rb`, `app/workers/scheduler/indexing_scheduler.rb`, `app/controllers/api/v2/search_controller.rb`, `db/migrate/20170317193015_add_search_index_to_accounts.rb`, `lib/mastodon/cli/search.rb`. Taken: `simple` and `:*` (Decision 5), an expression GIN index (Decision 7), loading hits back from the database (Decision 10), re-reading rows by id (Decision 12). Not taken: its deny-list of characters (Decision 6), its trust in the index's own filter (Decision 10), its silent fallback to Postgres (Decision 15).
  - **Zulip** (https://github.com/zulip/zulip, Python and Django; a chat server run by many organizations): Postgres full-text search by default, a second search backend switched on by one setting, `USING_PGROONGA = False` (`zproject/default_settings.py`), the same shape as `SEARCH_BACKEND`. Its message search is keyword search (`plainto_tsquery` in `zerver/lib/narrow.py`), not search as you type, so it informs the switch and the update queue (Decision 12) but not the matching. Its search code also always narrows to what the caller may read inside the query, with a comment warning of "polluting our narrow results with messages from other realms" (`ok_to_include_history`), the rule behind Decision 10.
  - **Saleor** (https://github.com/saleor/saleor, Python and Django; an e-commerce platform backed by its company): prefix search with `word:* & word:*` on `simple` (Decision 5), a deny-list that needed a backslash fix (Decision 6), rows marked dirty and rebuilt (Decision 12). Its prefix-search code is from 2026, after the wave of AI-written code that Clause 6.11's note warns about, so it counts as confirmation only, never as the source of a decision.

---

## Human checks

The checks start here. They run once, all together, in order, at the end of the plan (the human maintainer, 2026-12-22), on Postgres for checks 1 to 7 and on Elasticsearch for checks 8 to 11; check 12 puts Postgres back.

### Setup

1. In `.secrets`, set these three lines (change any that are already there; add those that aren't):
   ```
   SEED_DB_WITH_TEST_DATA=true
   ```
   ```
   SEARCH_BACKEND=postgres
   ```
   ```
   OPEN_DASHBOARDS=
   ```
   - The first fills the database with the superhero accounts and organizations at start-up. The second makes sure checks 1 to 7 run on Postgres. The third, empty, stops every `make upd` below from opening 11 dashboards in the browser.
2. Stop the stack, if it's running:
   ```shell
   make down
   ```
   - `make down` stops and removes the stack's containers. **It empties the database**: Postgres keeps its data only inside its container, so the next start begins from nothing, and the seed refills it. Elasticsearch's index is kept, in its own volume (Decision 24); check 8 empties it on purpose. That's why it's here: the exact totals below (15 accounts, peter's 4 organizations) hold only on a freshly seeded database, without what earlier plans' checks left behind.
3. Start it:
   ```shell
   make upd
   ```
   - `make upd` writes `.env` from `env.example` and `.secrets`, then builds and starts the stack in the background; the app runs the migrations and the seed before it answers. Searching changes nothing, so checks 1 to 7 need no reset between them.
   - If it stops with `dependency failed to start: container …-db_pg-1 is unhealthy`, run `make upd` again. After `make down` Postgres starts from an empty database; its health check now waits about a minute for that (open item 4), so this should be rare.
4. Every check logs in each user it acts as, at its own start: a login session ends 5 minutes after it was last renewed. A login is two commands: a CSRF token for a fresh cookie file, then the login itself (`docs/plans/17-security.md`, D2). Every request after it sends the cookie file with `-b` **and** saves into it with `-c`: when the app renews a session it sends a new cookie, and without `-c` curl would keep the old one, which stops working 5 minutes after the login. Searches are `GET`s, so they need no CSRF token.

### Who may search what

- **Account search:** ADMIN and SUPER_ADMIN. `miles-morales` is an ADMIN; `peter-parker` is a USER.
- **Organization search:** anyone logged in, over their own accepted memberships only. `peter-parker` is in all four seeded organizations (Owner of the Daily Bugle); `wade-wilson` in none; `bruce-wayne` has only a pending Avengers invitation; `diana-prince` only an expired one; `miles-morales` is in none.

### Account search (SCH.D2.AD.J1.A1, SCH.D1.US.J1.A1)

1. **An admin finds accounts by the first letters of a username, a second word, or an email domain: 200.**

   **Why:** every typed word matches the start of a word, in any order, and an email address is searched word by word (Decision 6), so `charles.xavier@xmen.org` holds the word `xmen` (SCH.D1.US.J1.A1). Only an admin may search accounts (SCH.D2.AD.J1.A1).

   **Acts on:** every account; the matches are `tony-stark`, `peter-parker`, and the three `@xmen.org` accounts (`ororo-munroe`, `jean-grey`, `charles-xavier`).

   A CSRF token for miles's cookie file:
   ```shell
   CSRF_TOKEN=$(curl -sS http://localhost:8000/api/v1/account/csrf-token/ \
     -c /tmp/miles-morales.cookies \
     | jq -r .csrf_token)
   ```
   - `-sS` hides the progress bar but still shows errors; `-c` starts a fresh cookie file holding the token's cookie; `| jq -r .csrf_token` takes the token out of the answer; `CSRF_TOKEN=$( … )` keeps it in a shell variable.

   Log in as `miles-morales`:
   ```shell
   curl -sS -w '%{stderr}%{http_code}\n' -X POST http://localhost:8000/api/v1/account/login/ \
     -b /tmp/miles-morales.cookies \
     -c /tmp/miles-morales.cookies \
     -H 'Content-Type: application/json' \
     -H "X-CSRF-Token: $CSRF_TOKEN" \
     -d '{"identifier": "miles-morales", "password": "WebSlingerHero1!"}' \
     | python3 -m json.tool
   ```
   - `-w '%{stderr}%{http_code}\n'` prints the status code on its own line, outside the JSON; `-X POST` sends a POST; `-b` sends the cookie file, `-c` writes back what the login sets; `-H` adds a header; `-d` is the JSON body; `| python3 -m json.tool` prints the JSON one field per line.

   Expect `200` and miles's whole profile, with `"role": "admin"`: the **proof** he may search accounts. Search `ton`:
   ```shell
   curl -sS -w '%{stderr}%{http_code}\n' 'http://localhost:8000/api/v1/users/search/?q=ton' \
     -b /tmp/miles-morales.cookies \
     -c /tmp/miles-morales.cookies \
     | python3 -m json.tool
   ```
   - `-b` sends miles's cookie file; `-c` saves into it any renewed cookie the answer brings (Setup, step 4). Every request below that has `-b` has `-c` for the same reason.

   Expect `200`, `"total": 1`, `"limit": 20`, `"offset": 0`, and one whole user object in `users`, with the same fields the users list shows: `"id": "e0000000-0000-4000-8000-000000000012"`, `"username": "tony-stark"`, `"email": "tony.stark@starkindustries.com"`, `"phone_number": "27821000012"`, `"role": "user"`, `"is_active": true`, `created_at` and `updated_at`, and `"description": "Genius, billionaire, philanthropist."`. Search `par pet`, the words in the other order (`%20` is a space):
   ```shell
   curl -sS -w '%{stderr}%{http_code}\n' 'http://localhost:8000/api/v1/users/search/?q=par%20pet' \
     -b /tmp/miles-morales.cookies \
     -c /tmp/miles-morales.cookies \
     | python3 -m json.tool
   ```
   Expect `200`, `"total": 1`, and `peter-parker`. Search `xmen`:
   ```shell
   curl -sS -w '%{stderr}%{http_code}\n' 'http://localhost:8000/api/v1/users/search/?q=xmen' \
     -b /tmp/miles-morales.cookies \
     -c /tmp/miles-morales.cookies \
     | python3 -m json.tool
   ```
   Expect `200`, `"total": 3`, each whole, in this order: `ororo-munroe` (`e0000000-0000-4000-8000-000000000001`), `jean-grey` (`…-000000000003`), `charles-xavier` (`…-000000000007`). All three match only in the email address, so they tie, and ties are ordered by `id`.

2. **A USER can't search accounts, whatever the search text: 403. Not logged in: 401.**

   **Why:** searching every account, email addresses included, is an admin's power, the same rule as the users list (SCH.D2.AD.J1.A1). 403, not 401: peter is logged in, his role is too low. With no cookie there is no caller: FastAPI's own cookie check refuses the request before any of the app's code runs, which is why that 401's body has a different shape from the app's errors.

   **Acts on:** every account.

   A CSRF token for peter's cookie file:
   ```shell
   CSRF_TOKEN=$(curl -sS http://localhost:8000/api/v1/account/csrf-token/ \
     -c /tmp/peter-parker.cookies \
     | jq -r .csrf_token)
   ```
   Log in as `peter-parker`:
   ```shell
   curl -sS -w '%{stderr}%{http_code}\n' -X POST http://localhost:8000/api/v1/account/login/ \
     -b /tmp/peter-parker.cookies \
     -c /tmp/peter-parker.cookies \
     -H 'Content-Type: application/json' \
     -H "X-CSRF-Token: $CSRF_TOKEN" \
     -d '{"identifier": "peter-parker", "password": "SpideySense2024!"}' \
     | python3 -m json.tool
   ```
   Expect `200` and peter's whole profile, with `"role": "user"`: the **proof** he is a plain user. Search `ton` as peter:
   ```shell
   curl -sS -w '%{stderr}%{http_code}\n' 'http://localhost:8000/api/v1/users/search/?q=ton' \
     -b /tmp/peter-parker.cookies \
     -c /tmp/peter-parker.cookies \
     | python3 -m json.tool
   ```
   Expect `403` and `{"code": "HTTP_403_FORBIDDEN", "message": "Not authorized."}`. The same search with no cookie (there's no `-b`):
   ```shell
   curl -sS -w '%{stderr}%{http_code}\n' 'http://localhost:8000/api/v1/users/search/?q=ton' \
     | python3 -m json.tool
   ```
   Expect `401` and `{"detail": "Not authenticated"}`.

3. **No match is an empty page; text that is too short, missing or a piece of SQL is refused or harmless: 200, 400, 422.**

   **Why:** finding nothing is a normal answer, so 200, not 404 (SCH.D1.US.J1.A1). A `q` under 2 characters breaks a domain rule (400); no `q` at all is a malformed request that FastAPI refuses first (422). Only letters and digits reach the database, so SQL typed into the box is just three words, `drop`, `table` and `users`, which no account matches all of, and it can't cause a 500.

   **Acts on:** every account.

   A CSRF token for miles's cookie file:
   ```shell
   CSRF_TOKEN=$(curl -sS http://localhost:8000/api/v1/account/csrf-token/ \
     -c /tmp/miles-morales.cookies \
     | jq -r .csrf_token)
   ```
   Log in as `miles-morales`:
   ```shell
   curl -sS -w '%{stderr}%{http_code}\n' -X POST http://localhost:8000/api/v1/account/login/ \
     -b /tmp/miles-morales.cookies \
     -c /tmp/miles-morales.cookies \
     -H 'Content-Type: application/json' \
     -H "X-CSRF-Token: $CSRF_TOKEN" \
     -d '{"identifier": "miles-morales", "password": "WebSlingerHero1!"}' \
     | python3 -m json.tool
   ```
   Expect `200` and `"role": "admin"`, so no refusal below is about his role. Search `zzzz`:
   ```shell
   curl -sS -w '%{stderr}%{http_code}\n' 'http://localhost:8000/api/v1/users/search/?q=zzzz' \
     -b /tmp/miles-morales.cookies \
     -c /tmp/miles-morales.cookies \
     | python3 -m json.tool
   ```
   Expect `200`, `"users": []` and `"total": 0`. Search ` t ` (one letter between spaces):
   ```shell
   curl -sS -w '%{stderr}%{http_code}\n' 'http://localhost:8000/api/v1/users/search/?q=%20t%20' \
     -b /tmp/miles-morales.cookies \
     -c /tmp/miles-morales.cookies \
     | python3 -m json.tool
   ```
   Expect `400` and `{"code": "HTTP_400_BAD_REQUEST", "message": "SearchQuery must be between 2 and 100 characters."}`: the spaces are trimmed, leaving one letter. Search with no `q`:
   ```shell
   curl -sS -w '%{stderr}%{http_code}\n' 'http://localhost:8000/api/v1/users/search/' \
     -b /tmp/miles-morales.cookies \
     -c /tmp/miles-morales.cookies \
     | python3 -m json.tool
   ```
   Expect `422` and FastAPI's own body: `"detail"` holding one error with `"type": "missing"`, `"loc": ["query", "q"]` and `"msg": "Field required"`. Search a piece of SQL:
   ```shell
   curl -sS -w '%{stderr}%{http_code}\n' -G http://localhost:8000/api/v1/users/search/ \
     -b /tmp/miles-morales.cookies \
     -c /tmp/miles-morales.cookies \
     --data-urlencode "q='); DROP TABLE users;--" \
     | python3 -m json.tool
   ```
   - `-G` with `--data-urlencode` puts the text in the URL as `q`, with every special character encoded.

   Expect `200`, `"users": []` and `"total": 0`. **Prove** the users table is untouched by listing it:
   ```shell
   curl -sS -w '%{stderr}%{http_code}\n' 'http://localhost:8000/api/v1/users/?limit=50' \
     -b /tmp/miles-morales.cookies \
     -c /tmp/miles-morales.cookies \
     | python3 -c 'import sys, json; d = json.load(sys.stdin); print(json.dumps(d, indent=4)); print("count:", len(d["users"]))'
   ```
   - `python3 -c '…'` prints the whole answer, one field per line, then how many users it holds.

   Expect `200`, every seeded user whole, and `count: 15`.

4. **Paging is capped: 422 past 100 a page or 10,000 deep; pages are stable.**

   **Why:** a search runs on every keystroke, so each request has a ceiling (Decision 4; SCH.D1.US.J1.A1). Results are ordered by rank then `id`, so two pages never share a user.

   **Acts on:** every account; the three `@xmen.org` ones.

   A CSRF token for miles's cookie file:
   ```shell
   CSRF_TOKEN=$(curl -sS http://localhost:8000/api/v1/account/csrf-token/ \
     -c /tmp/miles-morales.cookies \
     | jq -r .csrf_token)
   ```
   Log in as `miles-morales`:
   ```shell
   curl -sS -w '%{stderr}%{http_code}\n' -X POST http://localhost:8000/api/v1/account/login/ \
     -b /tmp/miles-morales.cookies \
     -c /tmp/miles-morales.cookies \
     -H 'Content-Type: application/json' \
     -H "X-CSRF-Token: $CSRF_TOKEN" \
     -d '{"identifier": "miles-morales", "password": "WebSlingerHero1!"}' \
     | python3 -m json.tool
   ```
   Expect `200`. Ask for 101 a page:
   ```shell
   curl -sS -w '%{stderr}%{http_code}\n' 'http://localhost:8000/api/v1/users/search/?q=xmen&limit=101' \
     -b /tmp/miles-morales.cookies \
     -c /tmp/miles-morales.cookies \
     | python3 -m json.tool
   ```
   Expect `422` and FastAPI's own body: one error at `"loc": ["query", "limit"]`, with `"msg": "Input should be less than or equal to 100"`. Ask for 10 starting at 9,991, one past 10,000:
   ```shell
   curl -sS -w '%{stderr}%{http_code}\n' 'http://localhost:8000/api/v1/users/search/?q=xmen&limit=10&offset=9991' \
     -b /tmp/miles-morales.cookies \
     -c /tmp/miles-morales.cookies \
     | python3 -m json.tool
   ```
   Expect `422` and one error at `"loc": ["query", "offset"]`, with `"msg": "offset + limit must be at most 10000"` and `"input": 9991`. The first page of `xmen`, two at a time:
   ```shell
   curl -sS -w '%{stderr}%{http_code}\n' 'http://localhost:8000/api/v1/users/search/?q=xmen&limit=2&offset=0' \
     -b /tmp/miles-morales.cookies \
     -c /tmp/miles-morales.cookies \
     | python3 -m json.tool
   ```
   Expect `200`, `"total": 3`, `"limit": 2`, `"offset": 0`, and two whole users: `ororo-munroe` (`e0000000-0000-4000-8000-000000000001`), then `jean-grey` (`…-000000000003`). The second page:
   ```shell
   curl -sS -w '%{stderr}%{http_code}\n' 'http://localhost:8000/api/v1/users/search/?q=xmen&limit=2&offset=2' \
     -b /tmp/miles-morales.cookies \
     -c /tmp/miles-morales.cookies \
     | python3 -m json.tool
   ```
   Expect `200`, `"total": 3`, `"limit": 2`, `"offset": 2`, and one whole user: `charles-xavier` (`e0000000-0000-4000-8000-000000000007`). No user appears on both pages: together, the two pages hold the three `@xmen.org` accounts, each exactly once.

### Organization search (SCH.D3.OM.J1.A1, SCH.D3.OM.J1.A2)

5. **A member finds their organizations by name, by two words, and by description: 200.**

   **Why:** a member searches only their own accepted memberships, by name or description (SCH.D3.OM.J1.A1). That a name match ranks above a description match is pinned by the integration tests: no seeded search returns both. `heroes` is in two descriptions: the Avengers' ("Earth's mightiest heroes.") and the Defenders' ("Street-level heroes keeping Hell's Kitchen safe.").

   **Acts on:** peter-parker's four organizations: Avengers (`a0000000-0000-4000-8000-000000000001`), X-Men (`…-000000000002`), Defenders (`…-000000000003`), Daily Bugle (`…-000000000004`).

   A CSRF token for peter's cookie file:
   ```shell
   CSRF_TOKEN=$(curl -sS http://localhost:8000/api/v1/account/csrf-token/ \
     -c /tmp/peter-parker.cookies \
     | jq -r .csrf_token)
   ```
   Log in as `peter-parker`:
   ```shell
   curl -sS -w '%{stderr}%{http_code}\n' -X POST http://localhost:8000/api/v1/account/login/ \
     -b /tmp/peter-parker.cookies \
     -c /tmp/peter-parker.cookies \
     -H 'Content-Type: application/json' \
     -H "X-CSRF-Token: $CSRF_TOKEN" \
     -d '{"identifier": "peter-parker", "password": "SpideySense2024!"}' \
     | python3 -m json.tool
   ```
   Expect `200`. **Prove** his organizations:
   ```shell
   curl -sS -w '%{stderr}%{http_code}\n' http://localhost:8000/api/v1/organizations/ \
     -b /tmp/peter-parker.cookies \
     -c /tmp/peter-parker.cookies \
     | python3 -m json.tool
   ```
   Expect `200`, `"total": 4`: the Avengers, X-Men and Defenders with `"role": "member"`, the Daily Bugle with `"role": "owner"`, each with its description. Search `ave`:
   ```shell
   curl -sS -w '%{stderr}%{http_code}\n' 'http://localhost:8000/api/v1/organizations/search/?q=ave' \
     -b /tmp/peter-parker.cookies \
     -c /tmp/peter-parker.cookies \
     | python3 -m json.tool
   ```
   Expect `200`, `"total": 1`, and the Avengers whole, with the same fields as in his list: `"id": "a0000000-0000-4000-8000-000000000001"`, `"name": "Avengers"`, `"description": "Earth's mightiest heroes."`, `"role": "member"` and `"member_count": 3` (tony, natasha and peter; bruce's pending and diana's expired invitations don't count). Search `da bu`:
   ```shell
   curl -sS -w '%{stderr}%{http_code}\n' 'http://localhost:8000/api/v1/organizations/search/?q=da%20bu' \
     -b /tmp/peter-parker.cookies \
     -c /tmp/peter-parker.cookies \
     | python3 -m json.tool
   ```
   Expect `200`, `"total": 1`, and the Daily Bugle. Search `heroes`:
   ```shell
   curl -sS -w '%{stderr}%{http_code}\n' 'http://localhost:8000/api/v1/organizations/search/?q=heroes' \
     -b /tmp/peter-parker.cookies \
     -c /tmp/peter-parker.cookies \
     | python3 -m json.tool
   ```
   Expect `200`, `"total": 2`: the Avengers, then the Defenders, found by their descriptions. Search the whole word `avengers`, which is in the Avengers' name only:
   ```shell
   curl -sS -w '%{stderr}%{http_code}\n' 'http://localhost:8000/api/v1/organizations/search/?q=avengers' \
     -b /tmp/peter-parker.cookies \
     -c /tmp/peter-parker.cookies \
     | python3 -m json.tool
   ```
   Expect `200`, `"total": 1`, the Avengers: a whole word is a prefix that happens to be complete.

6. **An outsider, a pending invitee and an expired invitee find nothing, by name or by description: 200 with an empty page.**

   **Why:** an organization's existence is private to its members (SCH.D3.OM.J1.A2; ORG.D1.US.J2.A1). An invitation isn't a membership until it's accepted. An empty page, not 403 or 404: the search itself is allowed, it just has nothing of theirs to find.

   **Acts on:** the Avengers (`a0000000-0000-4000-8000-000000000001`); bruce's pending invitation to it (`b0000000-0000-4000-8000-000000000001`) and diana's expired one (`b0000000-0000-4000-8000-000000000002`).

   A CSRF token for wade's cookie file:
   ```shell
   CSRF_TOKEN=$(curl -sS http://localhost:8000/api/v1/account/csrf-token/ \
     -c /tmp/wade-wilson.cookies \
     | jq -r .csrf_token)
   ```
   Log in as `wade-wilson`:
   ```shell
   curl -sS -w '%{stderr}%{http_code}\n' -X POST http://localhost:8000/api/v1/account/login/ \
     -b /tmp/wade-wilson.cookies \
     -c /tmp/wade-wilson.cookies \
     -H 'Content-Type: application/json' \
     -H "X-CSRF-Token: $CSRF_TOKEN" \
     -d '{"identifier": "wade-wilson", "password": "MaximumEffort2024!!!"}' \
     | python3 -m json.tool
   ```
   Expect `200`. **Prove** wade belongs to no organization:
   ```shell
   curl -sS -w '%{stderr}%{http_code}\n' http://localhost:8000/api/v1/organizations/ \
     -b /tmp/wade-wilson.cookies \
     -c /tmp/wade-wilson.cookies \
     | python3 -m json.tool
   ```
   Expect `200`, `"organizations": []`, `"total": 0`. Search the Avengers' exact name, then a word from its description:
   ```shell
   curl -sS -w '%{stderr}%{http_code}\n' 'http://localhost:8000/api/v1/organizations/search/?q=avengers' \
     -b /tmp/wade-wilson.cookies \
     -c /tmp/wade-wilson.cookies \
     | python3 -m json.tool
   ```
   ```shell
   curl -sS -w '%{stderr}%{http_code}\n' 'http://localhost:8000/api/v1/organizations/search/?q=mightiest' \
     -b /tmp/wade-wilson.cookies \
     -c /tmp/wade-wilson.cookies \
     | python3 -m json.tool
   ```
   Expect `200`, `"organizations": []` and `"total": 0`, both times.

   A CSRF token for bruce's cookie file:
   ```shell
   CSRF_TOKEN=$(curl -sS http://localhost:8000/api/v1/account/csrf-token/ \
     -c /tmp/bruce-wayne.cookies \
     | jq -r .csrf_token)
   ```
   Log in as `bruce-wayne`:
   ```shell
   curl -sS -w '%{stderr}%{http_code}\n' -X POST http://localhost:8000/api/v1/account/login/ \
     -b /tmp/bruce-wayne.cookies \
     -c /tmp/bruce-wayne.cookies \
     -H 'Content-Type: application/json' \
     -H "X-CSRF-Token: $CSRF_TOKEN" \
     -d '{"identifier": "bruce-wayne", "password": "IAmTheNight2024!!"}' \
     | python3 -m json.tool
   ```
   Expect `200`. **Prove** he has a pending Avengers invitation:
   ```shell
   curl -sS -w '%{stderr}%{http_code}\n' http://localhost:8000/api/v1/organizations/invitations/ \
     -b /tmp/bruce-wayne.cookies \
     -c /tmp/bruce-wayne.cookies \
     | python3 -m json.tool
   ```
   Expect `200`, `"total": 1`, and an invitation with `"membership_id": "b0000000-0000-4000-8000-000000000001"` and `"organization_name": "Avengers"`. Search `avengers`:
   ```shell
   curl -sS -w '%{stderr}%{http_code}\n' 'http://localhost:8000/api/v1/organizations/search/?q=avengers' \
     -b /tmp/bruce-wayne.cookies \
     -c /tmp/bruce-wayne.cookies \
     | python3 -m json.tool
   ```
   Expect `200`, `"organizations": []`, `"total": 0`.

   diana's invitation is proved from the Avengers' member list, which only a member may read, so `peter-parker` logs in first. A CSRF token for peter's cookie file:
   ```shell
   CSRF_TOKEN=$(curl -sS http://localhost:8000/api/v1/account/csrf-token/ \
     -c /tmp/peter-parker.cookies \
     | jq -r .csrf_token)
   ```
   Log in as `peter-parker`:
   ```shell
   curl -sS -w '%{stderr}%{http_code}\n' -X POST http://localhost:8000/api/v1/account/login/ \
     -b /tmp/peter-parker.cookies \
     -c /tmp/peter-parker.cookies \
     -H 'Content-Type: application/json' \
     -H "X-CSRF-Token: $CSRF_TOKEN" \
     -d '{"identifier": "peter-parker", "password": "SpideySense2024!"}' \
     | python3 -m json.tool
   ```
   Expect `200`. **Prove** diana's invitation has expired, filtered to her row:
   ```shell
   curl -sS -w '%{stderr}%{http_code}\n' http://localhost:8000/api/v1/organizations/a0000000-0000-4000-8000-000000000001/members/ \
     -b /tmp/peter-parker.cookies \
     -c /tmp/peter-parker.cookies \
     | python3 -c 'import sys, json; print(json.dumps([m for m in json.load(sys.stdin)["members"] if m["username"] == "diana-prince"], indent=4))'
   ```
   - `python3 -c '…'` keeps only diana's row and prints it whole; the status code is printed on its own line first.

   Expect `200`, then one row with `"membership_id": "b0000000-0000-4000-8000-000000000002"`, `"accepted_at": null` and an `expires_at` in the past (3 days before the seed ran). A CSRF token for diana's cookie file:
   ```shell
   CSRF_TOKEN=$(curl -sS http://localhost:8000/api/v1/account/csrf-token/ \
     -c /tmp/diana-prince.cookies \
     | jq -r .csrf_token)
   ```
   Log in as `diana-prince`:
   ```shell
   curl -sS -w '%{stderr}%{http_code}\n' -X POST http://localhost:8000/api/v1/account/login/ \
     -b /tmp/diana-prince.cookies \
     -c /tmp/diana-prince.cookies \
     -H 'Content-Type: application/json' \
     -H "X-CSRF-Token: $CSRF_TOKEN" \
     -d '{"identifier": "diana-prince", "password": "AmazonWarrior$99"}' \
     | python3 -m json.tool
   ```
   Expect `200`. Search `avengers` as diana:
   ```shell
   curl -sS -w '%{stderr}%{http_code}\n' 'http://localhost:8000/api/v1/organizations/search/?q=avengers' \
     -b /tmp/diana-prince.cookies \
     -c /tmp/diana-prince.cookies \
     | python3 -m json.tool
   ```
   Expect `200`, `"organizations": []`, `"total": 0`.

7. **A platform admin gets no directory of organizations: 200 with an empty page.**

   **Why:** a platform role gives no access to organizations; they are private tenants (SCH.D3.OM.J1.A2). miles is an ADMIN in no organization, so his search finds none.

   **Acts on:** miles-morales's organizations (none); the Avengers (`a0000000-0000-4000-8000-000000000001`) is the name he tries.

   A CSRF token for miles's cookie file:
   ```shell
   CSRF_TOKEN=$(curl -sS http://localhost:8000/api/v1/account/csrf-token/ \
     -c /tmp/miles-morales.cookies \
     | jq -r .csrf_token)
   ```
   Log in as `miles-morales`:
   ```shell
   curl -sS -w '%{stderr}%{http_code}\n' -X POST http://localhost:8000/api/v1/account/login/ \
     -b /tmp/miles-morales.cookies \
     -c /tmp/miles-morales.cookies \
     -H 'Content-Type: application/json' \
     -H "X-CSRF-Token: $CSRF_TOKEN" \
     -d '{"identifier": "miles-morales", "password": "WebSlingerHero1!"}' \
     | python3 -m json.tool
   ```
   Expect `200` and `"role": "admin"`. **Prove** he belongs to no organization:
   ```shell
   curl -sS -w '%{stderr}%{http_code}\n' http://localhost:8000/api/v1/organizations/ \
     -b /tmp/miles-morales.cookies \
     -c /tmp/miles-morales.cookies \
     | python3 -m json.tool
   ```
   Expect `200`, `"organizations": []`, `"total": 0`. Search `avengers`:
   ```shell
   curl -sS -w '%{stderr}%{http_code}\n' 'http://localhost:8000/api/v1/organizations/search/?q=avengers' \
     -b /tmp/miles-morales.cookies \
     -c /tmp/miles-morales.cookies \
     | python3 -m json.tool
   ```
   Expect `200`, `"organizations": []`, `"total": 0`.

### Search on Elasticsearch (SCH.D4.OP.J1.A1, SCH.D4.OP.J1.A2, SCH.D4.SY.J1.A1)

These run after checks 1 to 7, in this order. Check 8 restarts the stack, which empties and re-seeds the database; checks 9 and 11 then change data that only check 10 and check 11 rely on; check 12 restarts the stack twice and ends on Postgres.

8. **Switched to Elasticsearch, search answers from it: 503 before the indexes are built, then the same answers as on Postgres: 200.**

   **Why:** search must behave the same on both backends, with only `SEARCH_BACKEND` changed (SCH.D4.OP.J1.A1). Elasticsearch answers from its own copy, so the copy is built from Postgres with `search reindex`, an admin's command (SCH.D4.OP.J1.A2). The 503 before the rebuild is the proof the web app is really asking Elasticsearch: on Postgres the same search would answer 200.

   **Acts on:** the whole stack's settings, then every account and peter-parker's four organizations.

   In `.secrets`, change the `SEARCH_BACKEND` line to:
   ```
   SEARCH_BACKEND=elasticsearch
   ```
   - `make upd` copies it into `.env`, and seeing it there, also starts the `elasticsearch` container (the `search` profile). Its password is `ELASTICSEARCH_PASSWORD`, `elasticdev` by default, which the app reads too.

   Stop the stack:
   ```shell
   make down
   ```
   - As in Setup, this **empties the database**, and the next start re-seeds it. So checks 8 to 11 start from the seeded data again.

   Empty Elasticsearch too, so the 503 below can show the app really asks it:
   ```shell
   docker volume ls -q --filter name=elasticsearch_data | xargs -r docker volume rm
   ```
   - `docker volume ls -q --filter name=elasticsearch_data` lists the names of the volumes whose name contains `elasticsearch_data`: the bundled Elasticsearch's data (Decision 24); `| xargs -r docker volume rm` deletes them, and does nothing when there are none (`-r`), as on a first run. **It deletes the search index**; Grafana's, Prometheus's and Loki's volumes are left alone. It works only while the stack is down.

   Expect one volume name printed (ending in `_elasticsearch_data`), or nothing if Elasticsearch has never run here.

   Start it with the new setting:
   ```shell
   make upd
   ```
   - The first time, Docker downloads the Elasticsearch image, which can take a few minutes.
   - If it stops with `dependency failed to start: container …-db_pg-1 is unhealthy`, run `make upd` again. Postgres now gets about a minute to set up its empty database (open item 4), so this should be rare.

   Wait for Elasticsearch, which takes up to a minute to start:
   ```shell
   make ps
   ```
   - `make ps` lists the stack's containers and their state. Repeat it until the `elasticsearch` line says `(healthy)`. An `elasticvue` line appears too, the dashboard check 10 opens (it starts only in development, with Elasticsearch).

   A CSRF token for miles's cookie file:
   ```shell
   CSRF_TOKEN=$(curl -sS http://localhost:8000/api/v1/account/csrf-token/ \
     -c /tmp/miles-morales.cookies \
     | jq -r .csrf_token)
   ```
   Log in as `miles-morales`:
   ```shell
   curl -sS -w '%{stderr}%{http_code}\n' -X POST http://localhost:8000/api/v1/account/login/ \
     -b /tmp/miles-morales.cookies \
     -c /tmp/miles-morales.cookies \
     -H 'Content-Type: application/json' \
     -H "X-CSRF-Token: $CSRF_TOKEN" \
     -d '{"identifier": "miles-morales", "password": "WebSlingerHero1!"}' \
     | python3 -m json.tool
   ```
   Expect `200` and `"role": "admin"`. Search `ton` before the indexes exist:
   ```shell
   curl -sS -w '%{stderr}%{http_code}\n' 'http://localhost:8000/api/v1/users/search/?q=ton' \
     -b /tmp/miles-morales.cookies \
     -c /tmp/miles-morales.cookies \
     | python3 -m json.tool
   ```
   Expect `503` and `{"code": "HTTP_503_SERVICE_UNAVAILABLE", "message": "Service temporarily unavailable. Please try again later."}`: Elasticsearch has no accounts index yet, so the search fails closed (Decision 15).

   Build both indexes from Postgres, as an admin:
   ```shell
   make cli args="search reindex"
   ```
   - `make cli` runs the app's CLI inside the running app container; `args` is the command. It asks two questions. Answer `Username:` with:
     ```
     miles-morales
     ```
     and `Password:` (it isn't shown as you type) with:
     ```
     WebSlingerHero1!
     ```
   Expect this JSON (printed over several lines): `{"backend": "elasticsearch", "rebuilt": [{"index": "search_accounts", "documents": 15}, {"index": "search_organizations", "documents": 4}]}`: the 15 seeded accounts and 4 seeded organizations.

   As miles again (his session from above is kept up to date by `-c`), search `ton` now that the indexes exist:
   ```shell
   curl -sS -w '%{stderr}%{http_code}\n' 'http://localhost:8000/api/v1/users/search/?q=ton' \
     -b /tmp/miles-morales.cookies \
     -c /tmp/miles-morales.cookies \
     | python3 -m json.tool
   ```
   Expect `200`, `"total": 1`, and `tony-stark` whole, as on Postgres. Search `par pet`:
   ```shell
   curl -sS -w '%{stderr}%{http_code}\n' 'http://localhost:8000/api/v1/users/search/?q=par%20pet' \
     -b /tmp/miles-morales.cookies \
     -c /tmp/miles-morales.cookies \
     | python3 -m json.tool
   ```
   Expect `200`, `"total": 1`, and `peter-parker`. Search `xmen`:
   ```shell
   curl -sS -w '%{stderr}%{http_code}\n' 'http://localhost:8000/api/v1/users/search/?q=xmen' \
     -b /tmp/miles-morales.cookies \
     -c /tmp/miles-morales.cookies \
     | python3 -m json.tool
   ```
   Expect `200`, `"total": 3`, each whole, in the same order as on Postgres: `ororo-munroe` (`e0000000-0000-4000-8000-000000000001`), `jean-grey` (`…-000000000003`), `charles-xavier` (`…-000000000007`).

   A CSRF token for peter's cookie file:
   ```shell
   CSRF_TOKEN=$(curl -sS http://localhost:8000/api/v1/account/csrf-token/ \
     -c /tmp/peter-parker.cookies \
     | jq -r .csrf_token)
   ```
   Log in as `peter-parker`:
   ```shell
   curl -sS -w '%{stderr}%{http_code}\n' -X POST http://localhost:8000/api/v1/account/login/ \
     -b /tmp/peter-parker.cookies \
     -c /tmp/peter-parker.cookies \
     -H 'Content-Type: application/json' \
     -H "X-CSRF-Token: $CSRF_TOKEN" \
     -d '{"identifier": "peter-parker", "password": "SpideySense2024!"}' \
     | python3 -m json.tool
   ```
   Expect `200`. Search `ave`:
   ```shell
   curl -sS -w '%{stderr}%{http_code}\n' 'http://localhost:8000/api/v1/organizations/search/?q=ave' \
     -b /tmp/peter-parker.cookies \
     -c /tmp/peter-parker.cookies \
     | python3 -m json.tool
   ```
   Expect `200`, `"total": 1`, the Avengers whole: `"role": "member"`, `"member_count": 3`, as on Postgres. Search `da bu`:
   ```shell
   curl -sS -w '%{stderr}%{http_code}\n' 'http://localhost:8000/api/v1/organizations/search/?q=da%20bu' \
     -b /tmp/peter-parker.cookies \
     -c /tmp/peter-parker.cookies \
     | python3 -m json.tool
   ```
   Expect `200`, `"total": 1`, the Daily Bugle, with `"role": "owner"`. Search `heroes`:
   ```shell
   curl -sS -w '%{stderr}%{http_code}\n' 'http://localhost:8000/api/v1/organizations/search/?q=heroes' \
     -b /tmp/peter-parker.cookies \
     -c /tmp/peter-parker.cookies \
     | python3 -m json.tool
   ```
   Expect `200`, `"total": 2`: the Avengers, then the Defenders, by their descriptions. Search `avengers`:
   ```shell
   curl -sS -w '%{stderr}%{http_code}\n' 'http://localhost:8000/api/v1/organizations/search/?q=avengers' \
     -b /tmp/peter-parker.cookies \
     -c /tmp/peter-parker.cookies \
     | python3 -m json.tool
   ```
   Expect `200`, `"total": 1`, the Avengers.

9. **A new organization, and its new name, are found within a few seconds, with no rebuild: 201, 200.**

   **Why:** every change to something searchable reaches Elasticsearch through the outbox (SCH.D4.SY.J1.A1; Decisions 12 and 18). It takes a moment, about 5 seconds here: the worker collects the outbox every 3 seconds (`CELERY_DRAIN_OUTBOX_INTERVAL_SECONDS`), runs the index handler, and Elasticsearch makes the write searchable about a second later. This check is the only one that walks that path with Celery on.

   **Acts on:** a new organization peter creates, "Wakanda Council"; its id is random, so it is kept in `$ORG_ID`.

   A CSRF token for peter's cookie file:
   ```shell
   CSRF_TOKEN=$(curl -sS http://localhost:8000/api/v1/account/csrf-token/ \
     -c /tmp/peter-parker.cookies \
     | jq -r .csrf_token)
   ```
   Log in as `peter-parker`:
   ```shell
   curl -sS -w '%{stderr}%{http_code}\n' -X POST http://localhost:8000/api/v1/account/login/ \
     -b /tmp/peter-parker.cookies \
     -c /tmp/peter-parker.cookies \
     -H 'Content-Type: application/json' \
     -H "X-CSRF-Token: $CSRF_TOKEN" \
     -d '{"identifier": "peter-parker", "password": "SpideySense2024!"}' \
     | python3 -m json.tool
   ```
   Expect `200`. The login started a new session, so ask for its fresh CSRF token, which writes need:
   ```shell
   CSRF_TOKEN=$(curl -sS http://localhost:8000/api/v1/account/csrf-token/ \
     -b /tmp/peter-parker.cookies \
     -c /tmp/peter-parker.cookies \
     | jq -r .csrf_token)
   ```
   **Prove** nothing called Wakanda exists yet:
   ```shell
   curl -sS -w '%{stderr}%{http_code}\n' 'http://localhost:8000/api/v1/organizations/search/?q=wakanda' \
     -b /tmp/peter-parker.cookies \
     -c /tmp/peter-parker.cookies \
     | python3 -m json.tool
   ```
   Expect `200`, `"organizations": []`, `"total": 0`. Create it, saving the answer to a file:
   ```shell
   curl -sS -o /tmp/wakanda.json -w '%{http_code}\n' -X POST http://localhost:8000/api/v1/organizations/ \
     -b /tmp/peter-parker.cookies \
     -c /tmp/peter-parker.cookies \
     -H 'Content-Type: application/json' \
     -H "X-CSRF-Token: $CSRF_TOKEN" \
     -d '{"name": "Wakanda Council", "description": "Guardians of a hidden kingdom."}'
   ```
   - `-o /tmp/wakanda.json` saves the answer to a file, so it can be both shown and read below; `-w '%{http_code}\n'` prints the status code.

   Expect `201`. Show the answer:
   ```shell
   python3 -m json.tool /tmp/wakanda.json
   ```
   Expect the whole new organization: an `id`, `"name": "Wakanda Council"`, `"description": "Guardians of a hidden kingdom."` and `created_at`. Keep its id for the rename:
   ```shell
   ORG_ID=$(jq -r .id /tmp/wakanda.json)
   ```
   - `jq -r .id` reads the `id` out of the saved answer; `ORG_ID=$( … )` keeps it in a shell variable.

   Wait about 5 seconds, then search `wakanda`:
   ```shell
   curl -sS -w '%{stderr}%{http_code}\n' 'http://localhost:8000/api/v1/organizations/search/?q=wakanda' \
     -b /tmp/peter-parker.cookies \
     -c /tmp/peter-parker.cookies \
     | python3 -m json.tool
   ```
   Expect `200`, `"total": 1`, and Wakanda Council whole, with `"role": "owner"` and `"member_count": 1`. If it's still empty, wait another 5 seconds and search again:
   ```shell
   curl -sS -w '%{stderr}%{http_code}\n' 'http://localhost:8000/api/v1/organizations/search/?q=wakanda' \
     -b /tmp/peter-parker.cookies \
     -c /tmp/peter-parker.cookies \
     | python3 -m json.tool
   ```
   If it's still empty after 15 seconds, the change didn't reach Elasticsearch. Look at the worker's log for `Background event handler failed`:
   ```shell
   make logs service=worker tail=50
   ```
   - `service=worker` shows only the Celery worker's log; `tail=50` its last 50 lines. It keeps following the log: press `Ctrl+C` to stop.

   Rename it:
   ```shell
   curl -sS -w '%{stderr}%{http_code}\n' -X PATCH "http://localhost:8000/api/v1/organizations/$ORG_ID/" \
     -b /tmp/peter-parker.cookies \
     -c /tmp/peter-parker.cookies \
     -H 'Content-Type: application/json' \
     -H "X-CSRF-Token: $CSRF_TOKEN" \
     -d '{"name": "Golden City Council"}' \
     | python3 -m json.tool
   ```
   Expect `200`, and the organization with `"name": "Golden City Council"` and the same `id` and description. Wait about 5 seconds, then search `golden`:
   ```shell
   curl -sS -w '%{stderr}%{http_code}\n' 'http://localhost:8000/api/v1/organizations/search/?q=golden' \
     -b /tmp/peter-parker.cookies \
     -c /tmp/peter-parker.cookies \
     | python3 -m json.tool
   ```
   Expect `200`, `"total": 1`, and Golden City Council whole, with `"role": "owner"`. If it's still empty, wait another 5 seconds and search again:
   ```shell
   curl -sS -w '%{stderr}%{http_code}\n' 'http://localhost:8000/api/v1/organizations/search/?q=golden' \
     -b /tmp/peter-parker.cookies \
     -c /tmp/peter-parker.cookies \
     | python3 -m json.tool
   ```
   Search `wakanda` again:
   ```shell
   curl -sS -w '%{stderr}%{http_code}\n' 'http://localhost:8000/api/v1/organizations/search/?q=wakanda' \
     -b /tmp/peter-parker.cookies \
     -c /tmp/peter-parker.cookies \
     | python3 -m json.tool
   ```
   Expect `200`, `"organizations": []`, `"total": 0`: the old name is gone from the index, and no word of the description starts with `wakanda`.

10. **The reindex is safe to repeat: the same counts twice, 15 accounts and 5 organizations, the same answers, the dashboard shows exactly those two indexes, and the index survives a recreate.**

    **Why:** an operator may run it again at any time, to repair drift (SCH.D4.OP.J1.A2). Each run builds a new index and moves the alias in one step, so the second run leaves the same documents, and the old indexes are gone. The Elasticsearch dashboard lets the operator see that for themselves (SCH.D4.OP.J1.A3).

    **Acts on:** both indexes; peter-parker's organizations.

    Run it once:
    ```shell
    make cli args="search reindex"
    ```
    - Answer `Username:` with:
      ```
      miles-morales
      ```
      and `Password:` (it isn't shown as you type) with:
      ```
      WebSlingerHero1!
      ```
    Expect `{"backend": "elasticsearch", "rebuilt": [{"index": "search_accounts", "documents": 15}, {"index": "search_organizations", "documents": 5}]}` (printed over several lines): the 4 seeded organizations and check 9's Golden City Council. Run it again:
    ```shell
    make cli args="search reindex"
    ```
    - Answer `Username:` with:
      ```
      miles-morales
      ```
      and `Password:` with:
      ```
      WebSlingerHero1!
      ```
    Expect the same: `{"backend": "elasticsearch", "rebuilt": [{"index": "search_accounts", "documents": 15}, {"index": "search_organizations", "documents": 5}]}`. A CSRF token for peter's cookie file:
    ```shell
    CSRF_TOKEN=$(curl -sS http://localhost:8000/api/v1/account/csrf-token/ \
      -c /tmp/peter-parker.cookies \
      | jq -r .csrf_token)
    ```
    Log in as `peter-parker`:
    ```shell
    curl -sS -w '%{stderr}%{http_code}\n' -X POST http://localhost:8000/api/v1/account/login/ \
      -b /tmp/peter-parker.cookies \
      -c /tmp/peter-parker.cookies \
      -H 'Content-Type: application/json' \
      -H "X-CSRF-Token: $CSRF_TOKEN" \
      -d '{"identifier": "peter-parker", "password": "SpideySense2024!"}' \
      | python3 -m json.tool
    ```
    Expect `200`. Search `heroes`:
    ```shell
    curl -sS -w '%{stderr}%{http_code}\n' 'http://localhost:8000/api/v1/organizations/search/?q=heroes' \
      -b /tmp/peter-parker.cookies \
      -c /tmp/peter-parker.cookies \
      | python3 -m json.tool
    ```
    Expect `200`, `"total": 2`: the Avengers, then the Defenders, as before the rebuilds.

    Open the Elasticsearch dashboard:
    ```shell
    make open-dashboards OPEN_DASHBOARDS=elasticvue
    ```
    - `make open-dashboards` opens the listed dashboards in the browser; `OPEN_DASHBOARDS=elasticvue` on the command line picks just this one, whatever `.secrets` says (Setup left it empty).

    Expect the browser to open `http://localhost:8082` on Elasticvue's dashboard, already connected to a cluster named `bundled Elasticsearch` (Elasticsearch 9.6.0, 1 node), with no login asked for. Its indices list shows exactly two: one named `search_accounts-` followed by a long random suffix, holding 15 documents, and one named `search_organizations-` followed by a suffix, holding 5. No older copy is left from the first rebuild. Two things that look odd but are normal:
    - **The health is Yellow, with 2 unassigned shards.** Each index asks for one backup copy (a replica), and a single node has nowhere to put it.
    - **The summary counts more indices (5) than the list shows.** It includes Elasticsearch's own hidden indices, such as its security index; the list shows only yours.

    If the page opens but can't reach the cluster, that is a CORS refusal: the address in the browser must be `http://localhost:8082`, the one origin Elasticsearch allows.

    Now prove the index survives a recreate (Decision 24): restart every container, without `make down`:
    ```shell
    make upd
    ```
    - `make upd` recreates every container (`--force-recreate`), Elasticsearch's included, as a deploy would. Its data is in a volume, so the index stays.

    Wait for Elasticsearch:
    ```shell
    make ps
    ```
    - Repeat it until the `elasticsearch` line says `(healthy)`.

    A CSRF token for peter's cookie file:
    ```shell
    CSRF_TOKEN=$(curl -sS http://localhost:8000/api/v1/account/csrf-token/ \
      -c /tmp/peter-parker.cookies \
      | jq -r .csrf_token)
    ```
    Log in as `peter-parker`:
    ```shell
    curl -sS -w '%{stderr}%{http_code}\n' -X POST http://localhost:8000/api/v1/account/login/ \
      -b /tmp/peter-parker.cookies \
      -c /tmp/peter-parker.cookies \
      -H 'Content-Type: application/json' \
      -H "X-CSRF-Token: $CSRF_TOKEN" \
      -d '{"identifier": "peter-parker", "password": "SpideySense2024!"}' \
      | python3 -m json.tool
    ```
    Expect `200`. Search `golden`, with no reindex since the recreate:
    ```shell
    curl -sS -w '%{stderr}%{http_code}\n' 'http://localhost:8000/api/v1/organizations/search/?q=golden' \
      -b /tmp/peter-parker.cookies \
      -c /tmp/peter-parker.cookies \
      | python3 -m json.tool
    ```
    Expect `200`, `"total": 1`, and Golden City Council whole, with `"role": "owner"`: found in the index that outlived its container. Before Decision 24 this answered `503`.

11. **Someone who leaves an organization stops finding it at once, with no wait for the index: 204, then an empty page.**

    **Why:** who may see an organization is never stored in Elasticsearch; it is checked in Postgres at every search (Decision 10; SCH.D3.OM.J1.A2), so losing access needs no index update. This check changes seeded data: peter leaves the Avengers.

    **Acts on:** the Avengers (`a0000000-0000-4000-8000-000000000001`) and peter-parker's membership of it (`c0000000-0000-4000-8000-000000000012`).

    A CSRF token for peter's cookie file:
    ```shell
    CSRF_TOKEN=$(curl -sS http://localhost:8000/api/v1/account/csrf-token/ \
      -c /tmp/peter-parker.cookies \
      | jq -r .csrf_token)
    ```
    Log in as `peter-parker`:
    ```shell
    curl -sS -w '%{stderr}%{http_code}\n' -X POST http://localhost:8000/api/v1/account/login/ \
      -b /tmp/peter-parker.cookies \
      -c /tmp/peter-parker.cookies \
      -H 'Content-Type: application/json' \
      -H "X-CSRF-Token: $CSRF_TOKEN" \
      -d '{"identifier": "peter-parker", "password": "SpideySense2024!"}' \
      | python3 -m json.tool
    ```
    Expect `200`. The fresh CSRF token for this session:
    ```shell
    CSRF_TOKEN=$(curl -sS http://localhost:8000/api/v1/account/csrf-token/ \
      -b /tmp/peter-parker.cookies \
      -c /tmp/peter-parker.cookies \
      | jq -r .csrf_token)
    ```
    **Prove** he finds the Avengers now:
    ```shell
    curl -sS -w '%{stderr}%{http_code}\n' 'http://localhost:8000/api/v1/organizations/search/?q=avengers' \
      -b /tmp/peter-parker.cookies \
      -c /tmp/peter-parker.cookies \
      | python3 -m json.tool
    ```
    Expect `200`, `"total": 1`, the Avengers with `"role": "member"`. Leave it, by removing his own membership:
    ```shell
    curl -sS -o /dev/null -w '%{http_code}\n' -X DELETE \
      http://localhost:8000/api/v1/organizations/a0000000-0000-4000-8000-000000000001/members/c0000000-0000-4000-8000-000000000012/ \
      -b /tmp/peter-parker.cookies \
      -c /tmp/peter-parker.cookies \
      -H "X-CSRF-Token: $CSRF_TOKEN"
    ```
    - `-o /dev/null` drops the empty body; `-w '%{http_code}\n'` prints only the status code.

    Expect `204`. Straight away, search `avengers` again:
    ```shell
    curl -sS -w '%{stderr}%{http_code}\n' 'http://localhost:8000/api/v1/organizations/search/?q=avengers' \
      -b /tmp/peter-parker.cookies \
      -c /tmp/peter-parker.cookies \
      | python3 -m json.tool
    ```
    Expect `200`, `"organizations": []`, `"total": 0`, with no wait: the Avengers' document is unchanged in the index, but peter's access is checked in Postgres. **Prove** the membership is gone, by listing his organizations:
    ```shell
    curl -sS -w '%{stderr}%{http_code}\n' http://localhost:8000/api/v1/organizations/ \
      -b /tmp/peter-parker.cookies \
      -c /tmp/peter-parker.cookies \
      | python3 -m json.tool
    ```
    Expect `200`, `"total": 4`, each whole: X-Men and Defenders with `"role": "member"`, the Daily Bugle and Golden City Council with `"role": "owner"`, and no Avengers.

12. **A mistyped backend stops the app at start-up, naming the setting: the app never serves.**

    **Why:** a typo must not quietly fall back to another backend; the app refuses to start and says what is wrong (SCH.D4.OP.J1.A1).

    **Acts on:** the stack's settings. The check ends by putting Postgres back.

    In `.secrets`, change the `SEARCH_BACKEND` line to the typo:
    ```
    SEARCH_BACKEND=elastic
    ```
    Stop the stack (this empties the database again; nothing after this check needs it):
    ```shell
    make down
    ```
    Start it with the typo:
    ```shell
    make upd
    ```
    - If it stops with `dependency failed to start: container …-db_pg-1 is unhealthy`, run `make upd` again. Postgres now gets about a minute to set up its empty database (open item 4), so this should be rare.
    Look at the app's log:
    ```shell
    make logs service=app tail=30
    ```
    - `service=app` shows only the app container; `tail=30` its last 30 lines. It keeps following the log: press `Ctrl+C` to stop.

    Expect the app not to start serving. Its log shows the migrations running, then a traceback from `scripts/seed_db.py` (the seed runs before the app starts serving, and builds the app first, so it meets the setting first) containing these three lines: `1 validation error for SearchEnvConfig`, then `BACKEND`, then `Input should be 'postgres' or 'elasticsearch'`, followed by pydantic's `For further information visit https://errors.pydantic.dev/…` line, and then a line saying the app container exited. The field is named `BACKEND` because `SearchEnvConfig` reads every `SEARCH_` variable with that prefix taken off, so `BACKEND` is `SEARCH_BACKEND`.
    - On 2026-12-22 that last line read `app-1 exited with code 0`. The start-up script does pass the seed's failure on (`tests/base/unit/main/test_docker_entrypoint.py`), so that `0` came from Docker's side, not the app's. The next step shows the container's real state.

    See whether Docker is restarting the app:
    ```shell
    make ps
    ```
    - `make ps` lists the stack's containers and their state.

    Expect the `app` line's `STATUS` not to read `Up`. It reads `Restarting (1) …` if Docker is retrying the failed start (`restart: on-failure`), or `Exited (…)` if it gave up. Either way the app never serves. Which one appears is item 3 in the plan's human-check record.

    Put Postgres back: in `.secrets`, change the line to:
    ```
    SEARCH_BACKEND=postgres
    ```
    Stop the stack:
    ```shell
    make down
    ```
    Start it:
    ```shell
    make upd
    ```
    - If it stops with `dependency failed to start: container …-db_pg-1 is unhealthy`, run `make upd` again. Postgres now gets about a minute to set up its empty database (open item 4), so this should be rare.

    Then check that the stack is up:
    ```shell
    make ps
    ```
    Expect the `app` line `Up`, and no `elasticsearch` or `elasticvue` line.

### Re-check after the open-item fixes (SCH.D4.OP.J1.A1, SCH.D4.OP.J1.A2)

Checks 1 to 12 passed on 2026-12-22. The fixes that followed (open items 1, 2 and 4, and Decision 25's rename) are proven by tests, except three things only the real stack can show; this one pass covers them, and replaces running checks 8 to 12 again (the human maintainer, 2026-12-22: "Human checks are expensive"). Each command block opens with a `# CHECK 13.N` label (AGENTS.md Clause 9.6(d)), so the pasted output says which step it came from.

13. **A cold start comes up first time, `search reindex` exits cleanly, and the index survives a recreate.**

    **Why:**
    - Postgres now gets about a minute to start, so a fresh database no longer fails the first `make upd` (open item 4).
    - The CLI's Elasticsearch client now closes inside the command, so `search reindex` no longer prints `Unclosed connector` (open item 1).
    - Elasticsearch's data now lives in a volume, so `make upd`, which recreates every container, keeps the index (open item 2; Decision 24; SCH.D4.OP.J1.A1, SCH.D4.OP.J1.A2).

    **Acts on:** the stack's settings, both search indexes, and tony-stark's account.

    In `.secrets`, change the `SEARCH_BACKEND` line to:
    ```
    SEARCH_BACKEND=elasticsearch
    ```
    Stop the stack:
    ```shell
    # CHECK 13.1: stop the stack (empties the database, keeps Elasticsearch's volume)
    make down
    ```
    Start it:
    ```shell
    # CHECK 13.2: cold start, which must come up first time
    make upd
    ```
    - `make upd` writes `.env` from `env.example` and `.secrets`, then builds and starts every container. The app runs the migrations and the seed before it serves.

    Expect it to finish with every container `Started` or `Healthy`, and no `dependency failed to start: container …-db_pg-1 is unhealthy`. Wait for Elasticsearch:
    ```shell
    # CHECK 13.3: wait for Elasticsearch (repeat until healthy)
    make ps
    ```
    - `make ps` lists the stack's containers and their state.

    Expect the `elasticsearch` line to say `(healthy)`, within about a minute; if it doesn't yet, run the same block again. Build both indexes:
    ```shell
    # CHECK 13.4: rebuild both indexes, with no Unclosed connector after the JSON
    make cli args="search reindex"
    ```
    - `make cli` runs the app's CLI inside the app container. It asks two questions. Answer `Username:` with:
      ```
      miles-morales
      ```
      and `Password:` (it isn't shown as you type) with:
      ```
      WebSlingerHero1!
      ```
    Expect `{"backend": "elasticsearch", "rebuilt": [{"index": "search_accounts", "documents": 15}, {"index": "search_organizations", "documents": 4}]}` (printed over several lines), and then the prompt, with **no** `Unclosed connector` lines. Recreate every container, as a deploy would:
    ```shell
    # CHECK 13.5: recreate every container, Elasticsearch's included
    make upd
    ```
    - `make upd` recreates every container (`--force-recreate`). Elasticsearch's data is in its volume, so the index should stay.

    Wait for Elasticsearch again:
    ```shell
    # CHECK 13.6: wait for Elasticsearch after the recreate (repeat until healthy)
    make ps
    ```
    Expect the `elasticsearch` line to say `(healthy)`; if it doesn't yet, run the same block again. A CSRF token for miles's cookie file:
    ```shell
    # CHECK 13.7: a CSRF token for miles
    CSRF_TOKEN=$(curl -sS http://localhost:8000/api/v1/account/csrf-token/ \
      -c /tmp/miles-morales.cookies \
      | jq -r .csrf_token)
    ```
    - `-sS` hides the progress bar but shows errors; `-c` starts a fresh cookie file; `| jq -r .csrf_token` takes the token out of the answer; `CSRF_TOKEN=$( … )` keeps it in a shell variable. It prints nothing.

    Log in as `miles-morales`:
    ```shell
    # CHECK 13.8: log in as miles
    curl -sS -w '%{stderr}%{http_code}\n' -X POST http://localhost:8000/api/v1/account/login/ \
      -b /tmp/miles-morales.cookies \
      -c /tmp/miles-morales.cookies \
      -H 'Content-Type: application/json' \
      -H "X-CSRF-Token: $CSRF_TOKEN" \
      -d '{"identifier": "miles-morales", "password": "WebSlingerHero1!"}' \
      | python3 -m json.tool
    ```
    - `-w '%{stderr}%{http_code}\n'` prints the status code on its own line; `-X POST` sends a POST; `-b` sends the cookie file and `-c` saves what the answer sets; `-H` adds a header; `-d` is the JSON body; `| python3 -m json.tool` prints the JSON one field per line.

    Expect `200` and miles's profile, with `"role": "admin"`. Search `ton`, with no reindex since the recreate:
    ```shell
    # CHECK 13.9: search ton after the recreate, with no reindex
    curl -sS -w '%{stderr}%{http_code}\n' 'http://localhost:8000/api/v1/users/search/?q=ton' \
      -b /tmp/miles-morales.cookies \
      -c /tmp/miles-morales.cookies \
      | python3 -m json.tool
    ```
    Expect `200`, `"total": 1`, and `tony-stark` whole (`"id": "e0000000-0000-4000-8000-000000000012"`, `"email": "tony.stark@starkindustries.com"`): found in the index that outlived its container. Without the volume this answered `503`.

    Put Postgres back: in `.secrets`, change the line to:
    ```
    SEARCH_BACKEND=postgres
    ```
    Stop the stack:
    ```shell
    # CHECK 13.10: stop the stack
    make down
    ```
    Start it:
    ```shell
    # CHECK 13.11: cold start on Postgres, which must come up first time
    make upd
    ```
    Expect it to finish with no `unhealthy`. Then check what's running:
    ```shell
    # CHECK 13.12: the stack on Postgres
    make ps
    ```
    Expect the `app` line `Up`, and no `elasticsearch` or `elasticvue` line.

Human checks end here.
