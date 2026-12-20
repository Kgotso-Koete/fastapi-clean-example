"""
The CSRF token signer (docs/plans/17-security.md, Step 2c; Decisions 6, 54 and 57; SEC.D2.AT.J1.A2).

SEC.D2.AT.J1.A2, an abuse case: an attacker wants to make a logged-in user's browser change their
account from the attacker's own site, so that they change the user's password or data without the
user knowing. It's stopped by a CSRF token: every request that changes something must carry one,
in a header, and another site can't produce a valid one.

A token is a random value plus a signature (an HMAC, OWASP's "signed double-submit cookie"): the
server signs the random value together with what the token is tied to, the user's session (or
"anonymous" before login), using a key only the server knows. So:
- nobody without the key can make a token the server accepts;
- a token made for one session doesn't work for another, or after logging in;
- nothing needs storing on the server: the signature proves the token is ours.

These tests use the signer on its own, with a made-up key, as the middleware will.
"""

import pytest

from app.base.inbound.http.csrf.token_signer import ANONYMOUS, CsrfTokenSigner

pytestmark = pytest.mark.story("SEC.D2.AT.J1.A2")

_KEY = b"a-test-pepper-of-at-least-32-bytes-long"
_SESSION = "session:abc123"


def test_a_token_is_valid_for_what_it_was_made_for() -> None:
    signer = CsrfTokenSigner(secret=_KEY)

    token = signer.issue(_SESSION)

    assert signer.is_valid(token, _SESSION)


def test_a_token_made_before_login_is_valid_only_before_login() -> None:
    # Logging in ties the user to a session, so the anonymous token stops working and a fresh one
    # is issued: a token another site planted before login is useless afterwards.
    signer = CsrfTokenSigner(secret=_KEY)

    token = signer.issue(ANONYMOUS)

    assert signer.is_valid(token, ANONYMOUS)
    assert not signer.is_valid(token, _SESSION)


def test_a_token_for_one_session_doesnt_work_for_another() -> None:
    signer = CsrfTokenSigner(secret=_KEY)

    token = signer.issue("session:alice")

    assert not signer.is_valid(token, "session:mallory")


def test_a_token_signed_with_another_key_is_refused() -> None:
    # Someone who doesn't know the server's key (the pepper) can't make a token it accepts.
    token = CsrfTokenSigner(secret=b"another-key-the-attacker-made-up-0000").issue(_SESSION)

    assert not CsrfTokenSigner(secret=_KEY).is_valid(token, _SESSION)


def test_a_token_with_a_changed_random_part_is_refused() -> None:
    signer = CsrfTokenSigner(secret=_KEY)
    random_part, signature = signer.issue(_SESSION).split(".")
    # A first character that is certainly different from the one the token has.
    replacement = "A" if random_part[0] != "A" else "B"

    tampered = f"{replacement}{random_part[1:]}.{signature}"

    assert not signer.is_valid(tampered, _SESSION)


@pytest.mark.parametrize("token", ["", ".", "no-dot-at-all", "too.many.dots", "random.not-hex-signature"])
def test_a_malformed_token_is_refused_without_an_error(token: str) -> None:
    # Whatever a client sends, the answer is "not valid", never a crash (a 500).
    assert not CsrfTokenSigner(secret=_KEY).is_valid(token, _SESSION)


def test_every_token_is_different() -> None:
    # Each token holds fresh randomness, so seeing one tells nobody what the next will be.
    signer = CsrfTokenSigner(secret=_KEY)

    assert signer.issue(_SESSION) != signer.issue(_SESSION)
