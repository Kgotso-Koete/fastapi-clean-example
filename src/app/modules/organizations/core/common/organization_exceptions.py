from typing import ClassVar

from app.base.core.common.exceptions import BaseError


class InvalidMembershipExpiryError(BaseError):
    """
    Raised by OrganizationMembership's constructor when accepted_at and
    expires_at are not exactly one-set, one-None: a pending invitation must
    always expire, and an accepted membership never does.

    A programming error, not bad user input -- no caller-supplied value can
    produce it, so it deliberately has no HTTP error mapping (unlike
    BusinessTypeError's 400). Lives in core.common, not
    core/commands/organization_exceptions.py, because the entity that
    raises it lives in core.common, which must never import commands.
    """

    default_message: ClassVar[str] = "A pending invitation must have an expiry, and an accepted membership must not."


# An organization's images (docs/plans/12-file-storage.md, Step 8): raised by Organization's own
# methods, in core.common for the same reason as above. A full list is base's FileCountLimitError.


class OrganizationImageNotFoundError(BaseError):
    """
    No image with that id in this organization's `images` field: answered with 404. Another
    organization's image gets exactly this too, so nobody learns it exists (FIL.D5.AT.J2.A1).
    """

    default_message: ClassVar[str] = "Image not found."


class ImageOrderError(BaseError):
    """A new order that doesn't name every image of the organization exactly once: answered with 400."""

    default_message: ClassVar[str] = "Send every image's id exactly once, in the new order."


class OrganizationDocumentNotFoundError(BaseError):
    """
    No document with that id in this organization (docs/plans/12-file-storage.md, Step 9): answered
    with 404. Another organization's document gets exactly this too, so nobody learns it exists
    (FIL.D5.AT.J2.A1). In core.common, because the download query raises it as well, and queries
    may never import commands.
    """

    default_message: ClassVar[str] = "Document not found."
