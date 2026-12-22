"""
The Elasticsearch client, for when SEARCH_BACKEND=elasticsearch (docs/plans/11-search.md, Step 10;
Decision 17).

One client per process, made at start-up and closed at shutdown (main/ioc/search.py), like the
database engine: it keeps a pool of connections. Its major version must match the server's (9.x for
9.6.0), because "compatibility does not imply feature parity", and Elasticsearch's advice is to
"first upgrade Elasticsearch, then upgrade the Python client" (its Python client page). It takes
plain values, not ElasticsearchSettings: outbound may not import main, where the settings live.
"""

from elasticsearch import AsyncElasticsearch


def make_elasticsearch_client(
    *,
    url: str,
    username: str,
    password: str,
    request_timeout_s: float,
) -> AsyncElasticsearch:
    # Logs in as `username` with `password`. request_timeout bounds every call, so a hung
    # Elasticsearch gives a 503 instead of hanging the search (Decision 15).
    return AsyncElasticsearch(hosts=[url], basic_auth=(username, password), request_timeout=request_timeout_s)
