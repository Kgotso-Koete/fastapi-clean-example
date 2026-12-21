"""
The rate-limit counts are stored under a keyed hash of who is being counted, never the username or
IP address itself (docs/plans/17-security.md, D1; Decision 26). Without the pepper, a copy of the
counts table or of Redis says nothing about who was counted: there are only about 4 billion IPv4
addresses, so a plain hash could be reversed by hashing them all, but a keyed one can't be without
the key.
"""

from app.base.outbound.adapters.hmac_sha256_api_key_hasher import HmacSha256ApiKeyHasher
from app.base.outbound.adapters.hmac_sha256_rate_limit_key_hasher import HmacSha256RateLimitKeyHasher


def test_the_same_key_and_pepper_hash_identically() -> None:
    # The same caller must land on the same count every time.
    sut = HmacSha256RateLimitKeyHasher(pepper=b"Habanero")

    assert sut.hash("sign-up-per-ip:203.0.113.7") == sut.hash("sign-up-per-ip:203.0.113.7")


def test_different_keys_hash_differently() -> None:
    sut = HmacSha256RateLimitKeyHasher(pepper=b"Habanero")

    assert sut.hash("sign-up-per-ip:203.0.113.7") != sut.hash("sign-up-per-ip:203.0.113.8")


def test_different_peppers_hash_the_same_key_differently() -> None:
    # Proves the pepper is mixed in: without it, nobody can work out which address a hash is.
    key = "sign-up-per-ip:203.0.113.7"

    assert HmacSha256RateLimitKeyHasher(pepper=b"PepperA").hash(key) != HmacSha256RateLimitKeyHasher(
        pepper=b"PepperB"
    ).hash(key)


def test_it_never_matches_the_api_key_hasher_for_the_same_text_and_pepper() -> None:
    # Each use of the pepper gets its own sub-key, so a hash from one feature can never stand in
    # for a hash from another, even for the same text.
    text = "some-text"

    rate_limit_hash = HmacSha256RateLimitKeyHasher(pepper=b"Habanero").hash(text)
    api_key_hash = HmacSha256ApiKeyHasher(pepper=b"Habanero").hash(text)

    assert rate_limit_hash != api_key_hash


def test_hash_returns_a_sha256_hex_digest() -> None:
    result = HmacSha256RateLimitKeyHasher(pepper=b"Habanero").hash("sign-up-per-ip:203.0.113.7")

    # 64 lowercase hex characters: the on-disk shape of the counts' key column.
    assert len(result) == 64
    assert all(c in "0123456789abcdef" for c in result)
