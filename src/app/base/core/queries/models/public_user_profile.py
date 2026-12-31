"""
A person's public profile (docs/plans/18-public-profiles.md, Step 12; Decision 7): what anyone may
read about someone who made their profile public, and nothing else.
"""

from dataclasses import dataclass

from app.base.core.queries.models.own_profile import UserImageQm


@dataclass(frozen=True, slots=True)
class PublicUserProfileQm:
    # Never the id, email address, phone number, role, whether active, or dates (PUB.D3.AT.J1.A2):
    # the username is the profile's address, and the rest is what its owner chose to show.
    username: str
    description: str | None  # None when they have none
    images: list[UserImageQm]  # their picture, [] when they have none
