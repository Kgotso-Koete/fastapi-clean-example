from sqlalchemy import Column, DateTime, Index, Integer, String, Table

from app.base.outbound.adapters.rate_limit_bucket import RateLimitBucket
from app.base.outbound.persistence_sqla.registry import mapper_registry

rate_limit_buckets_table = Table(
    "rate_limit_buckets",
    mapper_registry.metadata,
    # A keyed SHA-256 hex digest of the rule's name and the caller (Decision 26): always 64
    # characters, and never a username or an IP address.
    Column("bucket_key", String(64), primary_key=True),
    Column("window_start", DateTime(timezone=True), primary_key=True),
    # Deliberately in no index, so each "+1" is a HOT update in Postgres: it rewrites the row in
    # place without touching any index, which keeps a write on every counted request cheap.
    Column("hits", Integer, nullable=False),
    Column("expires_at", DateTime(timezone=True), nullable=False),
    # For the clean-up job, which deletes rows whose expires_at has passed.
    Index("ix_rate_limit_buckets_expires_at", "expires_at"),
    # UNLOGGED: Postgres skips its write-ahead log for this table, so the writes are much cheaper.
    # The price is that the table is emptied after a database crash and isn't copied to replicas;
    # for counts that only live a window or two, that only resets everyone's limits once.
    prefixes=["UNLOGGED"],
)


def map_rate_limit_buckets_table() -> None:
    mapper_registry.map_imperatively(
        RateLimitBucket,
        rate_limit_buckets_table,
        properties={
            "bucket_key": rate_limit_buckets_table.c.bucket_key,
            "window_start": rate_limit_buckets_table.c.window_start,
            "hits": rate_limit_buckets_table.c.hits,
            "expires_at": rate_limit_buckets_table.c.expires_at,
        },
        column_prefix="__",
    )
