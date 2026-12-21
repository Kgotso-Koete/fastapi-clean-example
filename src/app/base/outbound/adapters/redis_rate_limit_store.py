"""
Keeps the abuse-limit counts in Redis, the optional store, chosen with RATE_LIMIT_STORE=redis
(docs/plans/17-security.md, Step 1k; Decisions 44 to 51).

Why Redis at all: on the Postgres store every counted request is a database write before the route
runs (2 per request, 4 with an API key). Redis keeps the counts in memory, so a flood costs the
database nothing. It's the same Redis server Celery uses, in a box (logical database) of its own,
REDIS_RATE_LIMIT_DB, 2 by default, so clearing one never wipes the other (Decision 46).

It only stores, exactly like the Postgres store. RateLimiter (core/common/services/rate_limiter.py)
works out the windows and decides who is over a limit; this class adds hits and reads counts back.
Both stores pass the same tests (test_rate_limit_store_contract.py, Decision 49), so a limit is
neither stricter nor looser on either.

How the counts look in Redis (Decision 48), for example in Redis Commander's "rate-limits" entry:

    rate_limit:9f2c...e1        a hash, which expires two windows after its last hit
        1767258000 -> 3         the previous window (its start, in Unix seconds): 3 hits
        1767258060 -> 1         this window: 1 hit

One hash per key, one field per window. The key is RateLimiter's hash of the rule and the caller
(Decision 26), so no IP address or email is ever written here. All of a key's windows live under
one Redis key, so `clear` is a single DEL.

Why Lua scripts: Redis runs one command at a time, but adding a hit, reading the previous window
and setting the expiry is three commands, and a refund must read before it writes ("only if above
0"). Redis runs a Lua script as if it were one command: nothing else can run in between, so two
requests at the same moment can never read the same count, and two refunds can never take a count
below 0. It's what our single `INSERT ... ON CONFLICT DO UPDATE` statement is to Postgres.
redis-py's register_script sends each script to Redis once and then calls it by its SHA-1, and
sends it again by itself if Redis has restarted and forgotten it.

Any Redis failure (Redis down, a dropped connection, the RATE_LIMIT_REDIS_TIMEOUT_SECONDS timeout)
comes out as StorageError, as from the Postgres store, so the limits behave the same during an
outage: login and sign-up fail closed with 503, and the request limits let requests through with a
warning (Decisions 7 and 36).
"""

import math
from datetime import timedelta
from typing import Final

from redis.asyncio import Redis
from redis.exceptions import RedisError

from app.base.core.common.ports.rate_limit_store import RateLimitStore, WindowCounts
from app.base.core.common.value_objects.utc_datetime import UtcDatetime
from app.base.outbound.exceptions import StorageError

# Every key this store writes starts with this, so its keys read clearly in Redis Commander.
KEY_PREFIX: Final[str] = "rate_limit:"

# add_hit, as one uninterruptible step.
#   KEYS[1]: the hash, rate_limit:<key>
#   ARGV[1]: this window's start, ARGV[2]: the previous window's start (both in Unix seconds)
#   ARGV[3]: how many seconds the hash lives after this hit (two windows)
# HGET answers `false` in Lua for a field that isn't there, hence the `or '0'`.
_ADD_HIT_SCRIPT: Final[str] = """
local current = redis.call('HINCRBY', KEYS[1], ARGV[1], 1)
local previous = tonumber(redis.call('HGET', KEYS[1], ARGV[2]) or '0')
-- Only this window and the previous one are ever read, so older windows are dropped here,
-- keeping each hash to two fields however long a caller keeps going.
for _, field in ipairs(redis.call('HKEYS', KEYS[1])) do
  if field ~= ARGV[1] and field ~= ARGV[2] then
    redis.call('HDEL', KEYS[1], field)
  end
end
redis.call('EXPIRE', KEYS[1], ARGV[3])
return {current, previous}
"""

# remove_hit, as one uninterruptible step: one hit back off a window, only if it has one.
#   KEYS[1]: the hash, rate_limit:<key>
#   ARGV[1]: the window's start (Unix seconds)
_REMOVE_HIT_SCRIPT: Final[str] = """
local hits = tonumber(redis.call('HGET', KEYS[1], ARGV[1]) or '0')
if hits > 0 then
  redis.call('HINCRBY', KEYS[1], ARGV[1], -1)
end
return hits
"""


class RedisRateLimitStore(RateLimitStore):
    def __init__(self, client: Redis) -> None:
        # The client is opened (on the counts' own box, with its timeouts) and closed by
        # RateLimitProvider (Decision 50); this class only uses it.
        self._client = client
        self._add_hit_script = client.register_script(_ADD_HIT_SCRIPT)
        self._remove_hit_script = client.register_script(_REMOVE_HIT_SCRIPT)

    async def add_hit(self, *, key: str, window_start: UtcDatetime, window: timedelta) -> WindowCounts:
        # The hash lives two windows after this hit: read as "this window" for one window and as
        # "the previous one" for one more. Counted from now, not from the window's start, so it is
        # never deleted earlier than the Postgres row would be, and it doesn't depend on the app's
        # clock and Redis's agreeing (Decision 48). Rounded up, so never a second too early.
        lifetime_s = math.ceil((2 * window).total_seconds())
        try:
            current, previous = await self._add_hit_script(
                keys=[_redis_key(key)],
                args=[_field(window_start), _field(UtcDatetime(window_start.value - window)), lifetime_s],
            )
        except RedisError as e:
            raise StorageError from e
        return WindowCounts(current=int(current), previous=int(previous))

    async def remove_hit(self, *, key: str, window_start: UtcDatetime) -> None:
        # Decision 30: a successful login gives back its hit on the per-IP count. Never below 0,
        # and a window with no hits is left alone, so a refund can never hand out extra attempts.
        try:
            await self._remove_hit_script(keys=[_redis_key(key)], args=[_field(window_start)])
        except RedisError as e:
            raise StorageError from e

    async def clear(self, *, key: str) -> None:
        # Every window of this key lives in its one hash, so one DEL forgets them all; other keys
        # are left alone.
        try:
            await self._client.delete(_redis_key(key))
        except RedisError as e:
            raise StorageError from e


def _redis_key(key: str) -> str:
    return f"{KEY_PREFIX}{key}"


def _field(window_start: UtcDatetime) -> str:
    # A window's start as whole Unix seconds. Every window starts on a whole second, because every
    # window length is a whole number of seconds (RateLimitSettings counts them in seconds).
    return str(int(window_start.value.timestamp()))
