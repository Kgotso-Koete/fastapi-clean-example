# 11. User and Organization Search

> **Status: researched and planned on 2026-12-21, not started.** Rewritten by the AI agent on autopilot, at the human maintainer's request, after the stories were approved and four decisions were taken (Decisions 1 to 4). The research behind it is in "How this plan was researched" below. Decisions 14 and 15 were taken by the human maintainer during the research. The stories and this plan are committed on their own, before the first RED (`AGENTS.md` Clause 13.3), and later commits update this plan with whatever the code teaches us.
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

Decisions 1 to 4 were taken by the human maintainer on 2026-12-21, one at a time (`AGENTS.md` Clause 6.6). Decisions 5 to 13 follow from the research and were taken by the AI agent on autopilot within those four; each says what it rests on, and any of them can be reopened. Decisions 14 and 15 were the human maintainer's, during the research.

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

A small HTTP dependency in base, `src/app/base/inbound/http/common/search_pagination.py`, reads `limit` (1 to 100, default 20) and `offset` (0 or more), refuses `offset + limit` over 10,000 with a 422, and gives back the existing `OffsetPaginationParams`. Both search routes use it (Decision 4).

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

- **Postgres** (default, no new infrastructure): `PostgresUserSearch` in `src/app/base/outbound/adapters/`, `PostgresOrganizationSearch` in `src/app/modules/organizations/outbound/adapters/` (Decisions 5 to 8).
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

**Step 2: search paging** (SCH.D1.US.J1.A1)
- Test: `tests/base/unit/inbound/http/common/test_search_pagination.py`: default 20; 1 and 100 accepted; 0 and 101 refused; `offset + limit` of 10,000 accepted and 10,001 refused, each with 422.
- Production: `search_pagination.py`.

**Step 3: account search on Postgres** (SCH.D2.AD.J1.A1, SCH.D1.US.J1.A1)
- Test: `tests/base/integration/with_infra/outbound/test_postgres_user_search.py`: `ton` finds `tony-stark`; `par pet` finds `peter-parker`; `xmen` finds the three `@xmen.org` accounts; a username match ranks above an email-only match; ties ordered by `id`; `total` right on every page; no match is an empty page; the same accounts and fields as `list_users`; `simple`'s stop words, if any, don't hide a seeded name; `Zoë` found by `zo` (Decision 6).
- Production: the port `user_search.py`; the search expression and its index in a new `src/app/base/outbound/persistence_sqla/mappings/user_search_index.py`; `PostgresUserSearch`; then the migration, generated by the human maintainer with `make migration msg="add the account search index"` and read by the agent (Decision 7).

**Step 4: `SearchUsers` and its route** (SCH.D2.AD.J1.A1)
- Test: unit `tests/base/unit/core/queries/test_search_users.py` (a USER is refused before the port is called; the request reaches the port unchanged). Integration `tests/base/integration/with_infra/inbound/http/test_search_users_route.py`: 200 for an ADMIN; 401 not logged in; 403 for a USER, whatever `q` is; 400 for `a`; 422 for no `q`, `limit=101` and `offset=9991&limit=10`; `'); DROP TABLE users;--` is a 200 or 400, never a 500.
- Production: `src/app/base/core/queries/search_users.py`, `src/app/base/inbound/http/users/search_users.py`, one `include_router` line in the users router, the binding in the web provider.

**Step 5: organization search on Postgres** (SCH.D3.OM.J1.A1, SCH.D3.OM.J1.A2)
- Test: `tests/modules/organizations/integration/with_infra/outbound/test_postgres_organization_search.py`: `ave` finds the Avengers; `da bu` the Daily Bugle; `heroes` the Avengers and the Defenders; a name match ranks above a description match; only accepted memberships; an outsider, a pending invitee, an expired invitee and a platform admin in no organization each get an empty page for an exact name and for words from a description; a member who leaves, and one who is removed, stop finding it at once.
- Production: the port `organization_search.py`; the expression and index in `src/app/modules/organizations/outbound/persistence_sqla/mappings/organization_search_index.py`; `PostgresOrganizationSearch`; the migration (`make migration msg="add the organization search index"`).

**Step 6: `SearchMyOrganizations` and its route** (SCH.D3.OM.J1.A1, SCH.D3.OM.J1.A2)
- Test: unit `tests/modules/organizations/unit/core/queries/test_search_my_organizations.py`; integration `…/inbound/http/test_search_my_organizations_route.py` (200; 401; 400; 422 as in Step 4). One journey test walks invite, accept, find it by search, get removed, no longer find it (`AGENTS.md` Clause 8.5(c)).
- Production: `search_my_organizations.py`, its route, one `include_router` line, the binding.

**Step 7: end of the Postgres half.** `make check`, then `make test-docker`, then the human checks for D1 to D3. No new seed data: the seeded accounts, organizations, descriptions and invitations already cover every check.

### Search on Elasticsearch (D4)

**Step 8: `SearchSettings`** (SCH.D4.OP.J1.A1)
- Test: `tests/base/unit/main/config/test_loader.py` gains `test_load_search_settings_reads_env_vars`; a unit test that an unknown `SEARCH_BACKEND` stops start-up.
- Production: `SearchSettings` in `src/app/base/main/config/settings.py` and its loader; `env.example` (`SEARCH_BACKEND=postgres`).

**Step 9: the Elasticsearch service and its test run** (SCH.D4.OP.J1.A1)
- The facts marked "to confirm at Step 9" above are read from the documentation first.
- Production: the `elasticsearch` Compose service under the `search` profile; the `search=elasticsearch` switch on `make test-docker` (Decision 13), which starts it in the throwaway stack and runs the search tests with `SEARCH_BACKEND=elasticsearch`; a test pinning its `127.0.0.1` binding, like plan 17's.

**Step 10: the Elasticsearch adapters** (SCH.D2.AD.J1.A1, SCH.D3.OM.J1.A1, A2, SCH.D4.OP.J1.A1)
- Test: Steps 3 and 5's adapter tests become one shared set that runs against whichever backend `SEARCH_BACKEND` names, so "the same search tests pass on both backends". Elasticsearch-only: an organization deleted from Postgres but still in the index is never shown; with Elasticsearch unreachable, both routes answer 503 and the connection error is logged (Decision 15).
- Production: the client and index definitions (analyzers, `id` keyword, Decision 9) in `src/app/base/outbound/search_elasticsearch/`; `ElasticsearchUserSearch`; `ElasticsearchOrganizationSearch` (Decision 10); the bindings choose by `SEARCH_BACKEND`.

**Step 11: keeping the index in step** (SCH.D4.SY.J1.A1)
- First, list every command that changes a username, an email, an organization's name or description, or deletes an account or organization (sign-up, admin create, CLI create, own and admin profile edits, organization create, edit and delete, and organizations deleted with an account), and the event each raises. Add an event where none exists.
- Test: unit tests for each index handler; an integration test that creating, renaming and deleting reach the index through the outbox.
- Production: the handlers, in `"background"` mode, each carrying only an id and re-reading the row (Decision 12); any missing events; their subscriptions in each unit's `module.py`, only when `SEARCH_BACKEND=elasticsearch`.

**Step 12: `search reindex`** (SCH.D4.OP.J1.A2)
- Research first: Elasticsearch's alias documentation.
- Test: CLI tests: refused without an admin login; rebuilds both indexes from Postgres; running it twice leaves the same documents; searches answer throughout.
- Production: the CLI command.

**Step 13: end of the Elasticsearch half.** `make check`, `make test-docker`, `make test-docker search=elasticsearch`, then the human checks for D4.

### Documentation

**Step 14:** a wiki page on search: both backends, how to switch, the few-seconds delay on Elasticsearch, the memory it needs, and how to add search to a new resource with `SearchQuery` and a port. Mark the roadmap item done in `docs/plans/0-production-readiness-roadmap.md` and its line in `README.md` (`AGENTS.md` Clause 12.9). A `CHANGELOG.md` entry.

---

## File Summary

**New**
- `src/app/base/core/common/value_objects/search_query.py`: the search box's rules
- `src/app/base/inbound/http/common/search_pagination.py`: the paging caps
- `src/app/base/core/queries/ports/user_search.py`, `src/app/base/core/queries/search_users.py`, `src/app/base/inbound/http/users/search_users.py`
- `src/app/base/outbound/persistence_sqla/mappings/user_search_index.py`, `src/app/base/outbound/adapters/postgres_user_search.py`, `src/app/base/outbound/adapters/elasticsearch_user_search.py`
- `src/app/base/outbound/search_elasticsearch/`: the client and index definitions
- `src/app/modules/organizations/core/queries/ports/organization_search.py`, `…/core/queries/search_my_organizations.py`, `…/inbound/http/private_api/search_my_organizations.py`
- `src/app/modules/organizations/outbound/persistence_sqla/mappings/organization_search_index.py`, `…/outbound/adapters/postgres_organization_search.py`, `…/outbound/adapters/elasticsearch_organization_search.py`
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
- **Human checks:** below. D1 to D3's run after Step 7, D4's after Step 13.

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

The checks start here. They use the routes this plan designs; anything the build changes is updated in them before they are run.

### Setup

1. In `.secrets`, set:
   ```
   SEED_DB_WITH_TEST_DATA=true
   ```
2. Start the stack:
   ```shell
   make upd
   ```
   - `make upd` writes `.env` from `env.example` and `.secrets`, then starts the stack in the background. The seed script fills the database with the superhero accounts and organizations. Searching changes nothing, so no check needs a reset.
3. Every check logs in each user it acts as, at its own start, because a session ends after 5 idle minutes. A login is two commands: a CSRF token for a fresh cookie file, then the login itself (`docs/plans/17-security.md`, D2). Searches are `GET`s, so they need only the cookie.

### Who may search what

- **Account search:** ADMIN and SUPER_ADMIN. `miles-morales` is an ADMIN; `peter-parker` is a USER.
- **Organization search:** anyone logged in, over their own accepted memberships only. `peter-parker` is in all four seeded organizations (Owner of the Daily Bugle); `wade-wilson` in none; `bruce-wayne` has only a pending Avengers invitation; `diana-prince` only an expired one; `miles-morales` is in none.

### Account search (SCH.D2.AD.J1.A1, SCH.D1.US.J1.A1)

1. **An admin finds accounts by the first letters of a username, a second word, or an email domain: 200.**

   **Why:** every typed word matches the start of a word, in any order, and an email address is searched word by word (Decision 6), so `charles.xavier@xmen.org` holds the word `xmen`. Only an admin may search accounts.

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
     | python3 -m json.tool
   ```
   Expect `200`, `"total": 1`, `"limit": 20`, `"offset": 0`, and one whole user object in `users`: `tony-stark`, with the same fields the users list shows. Search `par pet`, the words in the other order (`%20` is a space):
   ```shell
   curl -sS -w '%{stderr}%{http_code}\n' 'http://localhost:8000/api/v1/users/search/?q=par%20pet' \
     -b /tmp/miles-morales.cookies \
     | python3 -m json.tool
   ```
   Expect `200`, `"total": 1`, and `peter-parker`. Search `xmen`:
   ```shell
   curl -sS -w '%{stderr}%{http_code}\n' 'http://localhost:8000/api/v1/users/search/?q=xmen' \
     -b /tmp/miles-morales.cookies \
     | python3 -m json.tool
   ```
   Expect `200`, `"total": 3`, and `ororo-munroe`, `jean-grey` and `charles-xavier`, each whole. All three match only in the email address, so they tie, and their order is their `id`s' order.

2. **A USER can't search accounts, whatever the search text: 403. Not logged in: 401.**

   **Why:** searching every account, email addresses included, is an admin's power (the same rule as the users list). 403, not 401: peter is logged in, his role is too low. With no cookie there is no caller, so 401 comes before anything else.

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
     | python3 -m json.tool
   ```
   Expect `403` and an error body. The same search with no cookie (there's no `-b`):
   ```shell
   curl -sS -w '%{stderr}%{http_code}\n' 'http://localhost:8000/api/v1/users/search/?q=ton' \
     | python3 -m json.tool
   ```
   Expect `401` and `{"code": "HTTP_401_UNAUTHORIZED", "message": "Not authenticated."}`.

3. **No match is an empty page; text that is too short, missing or a piece of SQL is refused or harmless: 200, 400, 422.**

   **Why:** finding nothing is a normal answer, so 200, not 404. A `q` under 2 characters breaks a domain rule (400); no `q` at all is a malformed request that FastAPI refuses first (422). Only letters and digits reach the database, so SQL typed into the box is just three words, `drop`, `table` and `users`, which no account matches all of, and it can't cause a 500.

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
     | python3 -m json.tool
   ```
   Expect `200`, `"users": []` and `"total": 0`. Search ` t ` (one letter between spaces):
   ```shell
   curl -sS -w '%{stderr}%{http_code}\n' 'http://localhost:8000/api/v1/users/search/?q=%20t%20' \
     -b /tmp/miles-morales.cookies \
     | python3 -m json.tool
   ```
   Expect `400` and an error body naming the rule. Search with no `q`:
   ```shell
   curl -sS -w '%{stderr}%{http_code}\n' 'http://localhost:8000/api/v1/users/search/' \
     -b /tmp/miles-morales.cookies \
     | python3 -m json.tool
   ```
   Expect `422`. Search a piece of SQL:
   ```shell
   curl -sS -w '%{stderr}%{http_code}\n' -G http://localhost:8000/api/v1/users/search/ \
     -b /tmp/miles-morales.cookies \
     --data-urlencode "q='); DROP TABLE users;--" \
     | python3 -m json.tool
   ```
   - `-G` with `--data-urlencode` puts the text in the URL as `q`, with every special character encoded.

   Expect `200`, `"users": []` and `"total": 0`. **Prove** the users table is untouched by listing it:
   ```shell
   curl -sS -w '%{stderr}%{http_code}\n' 'http://localhost:8000/api/v1/users/?limit=50' \
     -b /tmp/miles-morales.cookies \
     | python3 -c 'import sys, json; d = json.load(sys.stdin); print(json.dumps(d, indent=4)); print("count:", len(d["users"]))'
   ```
   - `python3 -c '…'` prints the whole answer, one field per line, then how many users it holds.

   Expect `200`, every seeded user whole, and `count: 15`.

4. **Paging is capped: 422 past 100 a page or 10,000 deep; pages are stable.**

   **Why:** a search runs on every keystroke, so each request has a ceiling (Decision 4). Results are ordered by rank then `id`, so two pages never share a user.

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
     | python3 -m json.tool
   ```
   Expect `422`. Ask for 10 starting at 9,991, one past 10,000:
   ```shell
   curl -sS -w '%{stderr}%{http_code}\n' 'http://localhost:8000/api/v1/users/search/?q=xmen&limit=10&offset=9991' \
     -b /tmp/miles-morales.cookies \
     | python3 -m json.tool
   ```
   Expect `422`. The first page of `xmen`, two at a time:
   ```shell
   curl -sS -w '%{stderr}%{http_code}\n' 'http://localhost:8000/api/v1/users/search/?q=xmen&limit=2&offset=0' \
     -b /tmp/miles-morales.cookies \
     | python3 -m json.tool
   ```
   Expect `200`, two users, `"total": 3`. The second page:
   ```shell
   curl -sS -w '%{stderr}%{http_code}\n' 'http://localhost:8000/api/v1/users/search/?q=xmen&limit=2&offset=2' \
     -b /tmp/miles-morales.cookies \
     | python3 -m json.tool
   ```
   Expect `200`, one user, `"total": 3`, and not either of the first page's two. Together the pages hold `ororo-munroe`, `jean-grey` and `charles-xavier`.

### Organization search (SCH.D3.OM.J1.A1, SCH.D3.OM.J1.A2)

5. **A member finds their organizations by name, by two words, and by description, with a name match first: 200.**

   **Why:** a member searches only their own accepted memberships, by name or description. `heroes` is in two descriptions: the Avengers' ("Earth's mightiest heroes.") and the Defenders' ("Street-level heroes keeping Hell's Kitchen safe.").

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
     | python3 -m json.tool
   ```
   Expect `200`, `"total": 4`: the Avengers, X-Men and Defenders with `"role": "member"`, the Daily Bugle with `"role": "owner"`, each with its description. Search `ave`:
   ```shell
   curl -sS -w '%{stderr}%{http_code}\n' 'http://localhost:8000/api/v1/organizations/search/?q=ave' \
     -b /tmp/peter-parker.cookies \
     | python3 -m json.tool
   ```
   Expect `200`, `"total": 1`, and the Avengers whole, with the same fields as in his list. Search `da bu`:
   ```shell
   curl -sS -w '%{stderr}%{http_code}\n' 'http://localhost:8000/api/v1/organizations/search/?q=da%20bu' \
     -b /tmp/peter-parker.cookies \
     | python3 -m json.tool
   ```
   Expect `200`, `"total": 1`, and the Daily Bugle. Search `heroes`:
   ```shell
   curl -sS -w '%{stderr}%{http_code}\n' 'http://localhost:8000/api/v1/organizations/search/?q=heroes' \
     -b /tmp/peter-parker.cookies \
     | python3 -m json.tool
   ```
   Expect `200`, `"total": 2`: the Avengers and the Defenders, found by their descriptions. Search the whole word `avengers`, which is in the Avengers' name only:
   ```shell
   curl -sS -w '%{stderr}%{http_code}\n' 'http://localhost:8000/api/v1/organizations/search/?q=avengers' \
     -b /tmp/peter-parker.cookies \
     | python3 -m json.tool
   ```
   Expect `200`, `"total": 1`, the Avengers: a whole word is a prefix that happens to be complete.

6. **An outsider, a pending invitee and an expired invitee find nothing, by name or by description: 200 with an empty page.**

   **Why:** an organization's existence is private to its members (ORG.D1.US.J2.A1). An invitation isn't a membership until it's accepted. An empty page, not 403 or 404: the search itself is allowed, it just has nothing of theirs to find.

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
     | python3 -m json.tool
   ```
   Expect `200`, `"organizations": []`, `"total": 0`. Search the Avengers' exact name, then a word from its description:
   ```shell
   curl -sS -w '%{stderr}%{http_code}\n' 'http://localhost:8000/api/v1/organizations/search/?q=avengers' \
     -b /tmp/wade-wilson.cookies \
     | python3 -m json.tool
   ```
   ```shell
   curl -sS -w '%{stderr}%{http_code}\n' 'http://localhost:8000/api/v1/organizations/search/?q=mightiest' \
     -b /tmp/wade-wilson.cookies \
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
     | python3 -m json.tool
   ```
   Expect `200`, `"total": 1`, and an invitation with `"membership_id": "b0000000-0000-4000-8000-000000000001"` and `"organization_name": "Avengers"`. Search `avengers`:
   ```shell
   curl -sS -w '%{stderr}%{http_code}\n' 'http://localhost:8000/api/v1/organizations/search/?q=avengers' \
     -b /tmp/bruce-wayne.cookies \
     | python3 -m json.tool
   ```
   Expect `200`, `"organizations": []`, `"total": 0`.

   A CSRF token for diana's cookie file:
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
   Expect `200`. Her invitation is proved from the Avengers' member list, which only a member may read, so `peter-parker` logs in too. A CSRF token for peter's cookie file:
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
   curl -sS http://localhost:8000/api/v1/organizations/a0000000-0000-4000-8000-000000000001/members/ \
     -b /tmp/peter-parker.cookies \
     | python3 -c 'import sys, json; print(json.dumps([m for m in json.load(sys.stdin)["members"] if m["username"] == "diana-prince"], indent=4))'
   ```
   - `python3 -c '…'` keeps only diana's row and prints it whole.

   Expect one row with `"membership_id": "b0000000-0000-4000-8000-000000000002"`, `"accepted_at": null` and an `expires_at` in the past. Search `avengers` as diana:
   ```shell
   curl -sS -w '%{stderr}%{http_code}\n' 'http://localhost:8000/api/v1/organizations/search/?q=avengers' \
     -b /tmp/diana-prince.cookies \
     | python3 -m json.tool
   ```
   Expect `200`, `"organizations": []`, `"total": 0`.

7. **A platform admin gets no directory of organizations: 200 with an empty page.**

   **Why:** a platform role gives no access to organizations; they are private tenants. miles is an ADMIN in no organization, so his search finds none.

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
     | python3 -m json.tool
   ```
   Expect `200`, `"organizations": []`, `"total": 0`. Search `avengers`:
   ```shell
   curl -sS -w '%{stderr}%{http_code}\n' 'http://localhost:8000/api/v1/organizations/search/?q=avengers' \
     -b /tmp/miles-morales.cookies \
     | python3 -m json.tool
   ```
   Expect `200`, `"organizations": []`, `"total": 0`.

### Search on Elasticsearch (SCH.D4.OP.J1.A1, SCH.D4.OP.J1.A2, SCH.D4.SY.J1.A1)

Drafted now, and made exact at Step 13: the service's password setting, the CLI login's prompts and the reindex command's output are confirmed by Steps 9 and 12.

8. **Switched to Elasticsearch and rebuilt, the same searches give the same answers.** Set `SEARCH_BACKEND=elasticsearch` and the `search` profile in `.secrets`, run `make down` and `make upd`, then `make cli args="search reindex"` with an admin login. Repeat checks 1 and 5: the same results, totals and order.
9. **An unknown backend stops the app at start-up.** Set `SEARCH_BACKEND=elastic` (a typo), run `make down` and `make upd`: the app container exits, and its log names the setting and the two allowed values.
10. **A new organization appears within a few seconds; a removed member stops finding it at once.** As `peter-parker`, create an organization, search its name until it appears (a few seconds). As the Owner, remove a member of the Avengers; as that member, search `avengers` straight away: an empty page, with no wait for the index.
11. **The reindex is safe to repeat.** Run `make cli args="search reindex"` twice; repeat check 5's `heroes` search: the same two organizations.

Human checks end here.
