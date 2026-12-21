from dataclasses import dataclass
from datetime import datetime


@dataclass(eq=False, kw_only=True)
class RateLimitBucket:
    """
    One caller's count for one window of one abuse limit (docs/plans/17-security.md, D1; Decisions
    23, 24 and 28), as the Postgres store keeps it: a tally, like one slot in nginx's
    `limit_req_zone`, not a list of attempts.

    bucket_key is a keyed hash of the rule's name and the caller (Decision 26), so a row says
    nothing about who was counted or under which rule. window_start is the clock-aligned start of
    its window, and hits how many attempts fell in it, refused ones too (Decision 23).

    expires_at is window_start plus two windows: a row is read as "this window" for one window and
    as "the previous window" for one more, and after that nobody reads it again. The keys are
    hashed, so the clean-up job (SEC.D5.SY.J1.A1) can't tell which rule, and so which window
    length, a row belongs to; this column tells it when the row can go.

    Plain outbound record, not a core domain entity, like OutboxMessage beside it: the core's
    concepts are RateLimitRule, WindowCounts and RateLimiter, and this is only how the Postgres
    store keeps WindowCounts.
    """

    bucket_key: str
    window_start: datetime
    hits: int
    expires_at: datetime
