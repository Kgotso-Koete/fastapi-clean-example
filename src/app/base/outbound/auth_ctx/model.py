from dataclasses import dataclass
from typing import NewType

from app.base.core.common.entities.types_ import UserId
from app.base.core.common.value_objects.utc_datetime import UtcDatetime

SessionId = NewType("SessionId", str)


@dataclass(eq=False, kw_only=True)
class AuthSession:
    """
    This class can become a domain entity in a new bounded context, enabling
    a monolithic architecture to become modular, while the other classes working
    with it are likely to become core and outbound layer components.

    For example, `LogIn` can become an interactor.
    """

    id_: SessionId
    user_id: UserId
    # When the user logged in, set once and never changed: the session ends SESSION_ABSOLUTE_TTL_MIN
    # after it, however often it's used (docs/plans/17-security.md, Step 2b; Decision 53).
    created_at: UtcDatetime
    # When the session ends if nobody uses it (the idle limit, SESSION_TTL_MIN); each use near the
    # end pushes it forward, never past the absolute deadline.
    expiration: UtcDatetime
