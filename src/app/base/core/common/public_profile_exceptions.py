from typing import ClassVar

from app.base.core.common.exceptions import BaseError


class PublicProfileNotFoundError(BaseError):
    """
    No public profile here (docs/plans/18-public-profiles.md, Decision 8): the organization or the
    person is private, deactivated, or doesn't exist. One class, with one message, for every case
    and for both kinds of profile, so the routes answer the same 404, byte for byte, and nobody can
    tell a private profile from a missing one (PUB.D3.AT.J1.A1).

    In core/common, not core/queries, so Organizations' query can raise it too.
    """

    default_message: ClassVar[str] = "Profile not found."
