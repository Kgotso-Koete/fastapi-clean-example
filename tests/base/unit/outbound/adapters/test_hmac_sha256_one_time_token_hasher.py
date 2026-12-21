"""
A one-time token is stored only as a keyed hash (docs/plans/17-security.md, Step 4a).

SEC.D4.US.J1.A1 and SEC.D4.US.J2.A1: a password-reset or email-verification link carries a token
that works like a password for one use, so the database never holds the token itself, only an
HMAC-SHA256 of it. Someone with a copy of the database can't use what's in it: the link needs the
token, and the hash can't be turned back into it. A fast hash is enough here, unlike a password,
because the token is 256 random bits, far beyond guessing (as for API keys,
HmacSha256ApiKeyHasher). The pepper is mixed in through a sub-key of its own,
"one-time-token-v1", so a hash made here never matches one made for an API key or a rate-limit
count, even for the same text (Decision 26's pattern).
"""

import pytest

from app.base.core.common.value_objects.one_time_token import OneTimeToken
from app.base.outbound.adapters.hmac_sha256_api_key_hasher import HmacSha256ApiKeyHasher
from app.base.outbound.adapters.hmac_sha256_one_time_token_hasher import HmacSha256OneTimeTokenHasher
from app.base.outbound.adapters.hmac_sha256_rate_limit_key_hasher import HmacSha256RateLimitKeyHasher

pytestmark = [pytest.mark.story("SEC.D4.US.J1.A1"), pytest.mark.story("SEC.D4.US.J2.A1")]

_PEPPER = b"Habanero"


def test_the_same_token_hashes_the_same_every_time() -> None:
    # Deterministic, so the token in a link finds its stored hash.
    sut = HmacSha256OneTimeTokenHasher(pepper=_PEPPER)
    token = OneTimeToken.generate()

    assert sut.hash(token) == sut.hash(token)


def test_different_tokens_hash_differently() -> None:
    sut = HmacSha256OneTimeTokenHasher(pepper=_PEPPER)

    assert sut.hash(OneTimeToken.generate()) != sut.hash(OneTimeToken.generate())


def test_the_hash_is_64_hex_characters_and_holds_nothing_of_the_token() -> None:
    sut = HmacSha256OneTimeTokenHasher(pepper=_PEPPER)
    token = OneTimeToken.generate()

    hashed = sut.hash(token)

    assert len(hashed) == 64
    int(hashed, 16)  # hexadecimal, or this raises
    assert token.value not in hashed


def test_different_peppers_hash_the_same_token_differently() -> None:
    # Proves the pepper is mixed in: a copy of the database alone can't make a matching hash.
    token = OneTimeToken.generate()

    assert HmacSha256OneTimeTokenHasher(pepper=b"PepperA").hash(token) != HmacSha256OneTimeTokenHasher(
        pepper=b"PepperB"
    ).hash(token)


def test_its_hashes_never_match_the_other_keyed_hashers_for_the_same_text() -> None:
    # Each feature that uses the pepper gets its own sub-key, so the three hashes of one text differ.
    token = OneTimeToken.generate()

    one_time = HmacSha256OneTimeTokenHasher(pepper=_PEPPER).hash(token)
    api_key = HmacSha256ApiKeyHasher(pepper=_PEPPER).hash(token.value)
    rate_limit = HmacSha256RateLimitKeyHasher(pepper=_PEPPER).hash(token.value)

    assert len({one_time, api_key, rate_limit}) == 3
