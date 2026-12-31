"""
Who may see a public profile (docs/plans/18-public-profiles.md, Decision 3).

An organization's Owner or Admin chooses it for the organization, and a person for themselves.
Everything starts PRIVATE: nobody without a reason sees anything. PUBLIC lets anyone, with or
without an account, read the small, fixed set of fields the public profile routes show
(PUB.D1.VI.J1.A1, PUB.D2.VI.J1.A1), and nothing else.

A StrEnum rather than a true/false flag, so the JSON reads `"visibility": "public"`, and a third
value (say, "signed-in users only") could be added later without breaking a client. It lives in
base's core because both base (a person's profile) and Organizations use it.
"""

from enum import StrEnum


class Visibility(StrEnum):
    PRIVATE = "private"
    PUBLIC = "public"
