"""
The session cookie's name (docs/plans/17-security.md, Step 2a; Decision 52; SEC.D2.AT.J1.A1).

SEC.D2.AT.J1.A1, an abuse case: an attacker wants to read a user's session cookie off the
network, so that they can act as the user. One of its defences is the cookie's name: a browser
accepts a cookie whose name starts with `__Host-` only if it is `Secure` (sent over HTTPS only),
has `Path=/` and no `Domain`, so it can't be sent over plain HTTP, nor set or overwritten by a
neighbouring subdomain.

A browser refuses a `__Host-` cookie that isn't `Secure`, and development runs on plain
http://localhost with COOKIE_SECURE=false. So the prefix follows COOKIE_SECURE (Decision 52): on
when the cookie is Secure, which production always is (the production safety check refuses
COOKIE_SECURE=false), and off on a laptop, where the cookie keeps the name COOKIE_NAME gives it.
"""

import pytest

from app.base.main.config.session_cookie import csrf_cookie_name, session_cookie_name
from app.base.main.config.settings import CookieSettings

pytestmark = pytest.mark.story("SEC.D2.AT.J1.A1")


@pytest.mark.story("SEC.D2.AT.J1.A2")
def test_the_csrf_cookie_gets_the_host_prefix_when_secure() -> None:
    # The CSRF token's cookie follows the same rule (Decision 57): in production a neighbouring
    # subdomain can't plant one, because a browser only accepts a __Host- cookie set by this host.
    assert csrf_cookie_name(CookieSettings(SECURE=True)) == "__Host-csrf_token"


@pytest.mark.story("SEC.D2.AT.J1.A2")
def test_the_csrf_cookie_keeps_its_plain_name_on_plain_http() -> None:
    assert csrf_cookie_name(CookieSettings(SECURE=False)) == "csrf_token"


def test_a_secure_cookie_gets_the_host_prefix() -> None:
    assert session_cookie_name(CookieSettings(SECURE=True)) == "__Host-auth_token"


def test_a_cookie_that_isnt_secure_keeps_its_name() -> None:
    # Development, over plain HTTP: a browser would refuse a __Host- cookie without Secure.
    assert session_cookie_name(CookieSettings(SECURE=False)) == "auth_token"


def test_the_prefix_goes_in_front_of_whatever_name_is_set() -> None:
    assert session_cookie_name(CookieSettings(NAME="sid", SECURE=True)) == "__Host-sid"
