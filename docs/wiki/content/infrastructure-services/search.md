# Search (Postgres / Elasticsearch)

!!! sourcefiles "Relevant Source Files/Folders"
    - [`src/app/base/core/common/value_objects/search_query.py`](../../../../src/app/base/core/common/value_objects/search_query.py) — `SearchQuery`, the rules every search box shares: letters and digits only, 2 to 100 characters, at most 5 words
    - [`src/app/base/core/queries/ports/user_search.py`](../../../../src/app/base/core/queries/ports/user_search.py) and [`src/app/modules/organizations/core/queries/ports/organization_search.py`](../../../../src/app/modules/organizations/core/queries/ports/organization_search.py) — the two search **ports**, one per searchable thing
    - [`src/app/base/outbound/adapters/`](../../../../src/app/base/outbound/adapters/) — `SqlaUserSearch` (Postgres's text search, through SQLAlchemy) and `ElasticsearchUserSearch`, the account search adapters, and the index's keepers (`*AccountSearchIndex`, `ElasticsearchAccountsIndexRebuilder`); Organizations has the same set in its own `outbound/adapters/`
    - [`src/app/base/outbound/search_elasticsearch/`](../../../../src/app/base/outbound/search_elasticsearch/) — the Elasticsearch client, the analyzers every index shares, and `rebuild_index`
    - [`src/app/base/main/ioc/search.py`](../../../../src/app/base/main/ioc/search.py) — which adapters `SEARCH_BACKEND` picks, at each entrypoint
    - [`src/app/base/main/cli/search.py`](../../../../src/app/base/main/cli/search.py) — `search reindex`
    - [`docs/plans/11-search.md`](../../../plans/11-search.md) — the plan, with every decision and its source

    > These links resolve when this page is opened as a raw `.md` file in an IDE like VS Code (cmd/ctrl-click follows them straight to the file) — they 404 in the browser here, since the rendered site doesn't serve the source tree itself. That's expected, not a bug.

## Two searches, two backends, one setting

An admin searches accounts (`GET /api/v1/users/search/?q=…`, by username or email address); any logged-in user searches their own organizations (`GET /api/v1/organizations/search/?q=…`, by name or description). Each typed word matches the start of a word, in any order: `par pet` finds `peter-parker`, and `xmen` finds `charles.xavier@xmen.org`, because every character that isn't a letter or a digit separates words.

Two backends answer, behind the same ports, chosen by one setting, `SEARCH_BACKEND`:

- **`postgres`, the default.** Postgres's own full-text search, with a GIN index on each table, kept up to date by Postgres in the same transaction as the row. Nothing new to run, and never stale.
- **`elasticsearch`, the optional upgrade.** Better ranking and room to grow, for a deployment that can afford one more service. Elasticsearch keeps its own copy of what is searched (ids, usernames and emails, organization names and descriptions), and nothing else: who may see an organization is checked in Postgres at every search, and the rows shown always come from Postgres.

!!! figure "One search, either backend"
    ```mermaid
    %%{init: {"theme": "default", "themeVariables": {"fontSize": "14px"}, "flowchart": {"nodeSpacing": 20, "rankSpacing": 16, "padding": 10, "useMaxWidth": false}}}%%
    flowchart LR
        route["GET …/search/?q=par pet"] --> query["SearchQuery\n(the shared rules)"]
        query --> port{"SEARCH_BACKEND?"}
        port -->|postgres, default| pg[("Postgres\nfull-text search")]
        port -->|elasticsearch| es[("Elasticsearch\nwhich ids match")]
        es --> rows[("Postgres:\nthe rows, and who may see them")]

        linkStyle default stroke-width:3px,stroke:#333333
    ```

## Switching to Elasticsearch

1. In `.secrets`, set `SEARCH_BACKEND=elasticsearch`. `make upd` then also starts the `elasticsearch` container (the `search` profile), with its password from `ELASTICSEARCH_PASSWORD`.
2. Run `make down`, then `make upd`, and wait until `make ps` shows the `elasticsearch` container `(healthy)`, up to a minute. Until then a search answers `503` "search is unavailable", and so does any search while Elasticsearch is down.
3. Build the indexes from Postgres, logging in as an admin: `make cli args="search reindex"`. It prints each index and how many documents it now holds.

The bundled Elasticsearch keeps its data in the named volume `elasticsearch_data`, so the index survives `make upd`, a deploy and a restart; `make down` keeps it too. If you change `ELASTICSEARCH_PASSWORD`, remove that volume while the stack is down (`docker volume ls -q --filter name=elasticsearch_data | xargs -r docker volume rm`), start again and rebuild: Elastic's docs don't say whether a new password applies to existing data.

Run `search reindex` again whenever an index may have drifted, after an outage or a restore. It builds a new index and moves the search's alias onto it in one step, so searches keep answering while it runs, and running it twice changes nothing.

**Seeing what the indexes hold.** In development, an Elasticvue dashboard runs beside the bundled container, already connected to it, at `http://localhost:8082` (`ELASTICVUE_PORT`). List `elasticvue` in `OPEN_DASHBOARDS` for `make upd` to open it. Elasticsearch allows that one address to call it from the browser (CORS), and never runs the dashboard in production.

**Memory.** The bundled container is capped at 1 GB (`mem_limit` in `docker-compose.yml`). Elasticsearch sizes its own heap from that. An Elasticsearch on another machine is reached over `https://`, with `ELASTICSEARCH_URL`, `ELASTICSEARCH_USERNAME` and `ELASTICSEARCH_PASSWORD`.

## Keeping Elasticsearch's copy up to date

Every change to something searchable raises a domain event: signing up, editing a profile, deleting an account, and creating, updating or deleting an organization. One handler per unit, `SyncAccountSearchIndex` and `SyncOrganizationSearchIndex`, takes only the id, reads the row as it is now, and writes its document or deletes it. Both are `"background"` handlers, so they go through the outbox and a crash can't lose them (see [Domain Events & Outbox](../core-patterns/domain-events-outbox.md)). On Postgres the same handlers run and do nothing.

So on Elasticsearch, a new or renamed account or organization takes a few seconds to show up in search: the worker delivers the event, and Elasticsearch makes a write searchable about a second later. Someone who loses access to an organization stops finding it at once, since memberships are never in the index. If Elasticsearch is down when a handler runs, the error is logged and `search reindex` repairs the copy.

## Adding search to a new resource

Follow organization search, the smallest complete example:

1. **A port in `core/queries/ports/`**, taking a `SearchQuery` and the paging, returning the same model the resource's list returns, so a search never shows more than the list it narrows.
2. **A query (use case)** that checks who may search, builds the `SearchQuery` from the text, and calls the port.
3. **A Postgres adapter**, with a GIN index declared beside the table's mapping, so `make migration` generates it.
4. **An Elasticsearch adapter**, its index described by an `IndexSpec`, an event for each change and a handler that syncs one row, and a rebuilder listed in the unit's `SEARCH_INDEX_REBUILDERS`, so `search reindex` rebuilds it too.
5. **The route**, with the shared paging (`limit` up to 100, `offset + limit` up to 10,000), and the same tests running against both backends: `make test-docker` for Postgres, `make test-docker search=elasticsearch` for Elasticsearch.

## `env.example`'s search variables

| Variable | Default | Notes |
|---|---|---|
| `SEARCH_BACKEND` | `postgres` | `postgres` or `elasticsearch`; anything else stops the app at start-up |
| `ELASTICSEARCH_URL` | `http://elasticsearch:9200` | the bundled container; `https://` for one on another machine |
| `ELASTICSEARCH_USERNAME` / `ELASTICSEARCH_PASSWORD` | `elastic` / `elasticdev` | the password is also the bundled container's |
| `ELASTICSEARCH_REQUEST_TIMEOUT_S` | `5` | how long a search waits before answering `503` |
| `ELASTICSEARCH_PORT` | `9200` | the bundled container's port on `127.0.0.1` |
| `ELASTICVUE_PORT` | `8082` | the Elasticvue dashboard's port on `127.0.0.1` (development only) |
