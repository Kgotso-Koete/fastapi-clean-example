"""
Which "caller" a request counts against, for the per-IP abuse limits (docs/plans/17-security.md,
Step 1a).

An IPv4 address counts on its own. An IPv6 caller counts by their network block, because an
internet provider gives one connection a whole /64 and an attacker could use a fresh address from
it on every request. The addresses below come from the ranges set aside for documentation
(203.0.113.0/24 and 2001:db8::/32), so none of them belongs to anyone real.
"""

import pytest
from starlette.requests import HTTPConnection

from app.base.inbound.http.client_ip_bucket import UNKNOWN_CALLER, client_ip_bucket, request_client_ip_bucket

# Every test here proves part of the "IP address" definition that the per-IP limits share, so the
# markers are set once for the whole file (tests/conftest.py counts module-level markers too).
pytestmark = [
    pytest.mark.story("SEC.D1.AT.J1.A2"),
    pytest.mark.story("SEC.D1.AT.J1.A3"),
    pytest.mark.story("SEC.D1.AT.J2.A1"),
]

# The plan's default IPv6 prefix length (docs/plans/17-security.md, D1 "Defaults").
_DEFAULT_PREFIX = 64


def test_an_ipv4_address_is_its_own_bucket() -> None:
    assert client_ip_bucket("203.0.113.7", ipv6_prefix_length=_DEFAULT_PREFIX) == "203.0.113.7"


def test_an_ipv4_address_in_ipv6_form_is_turned_back_into_ipv4() -> None:
    # A dual-stack server reports an IPv4 caller as ::ffff:<the IPv4 address>. Turned back, it
    # shares the same counter as the plain IPv4 form, instead of getting a second one.
    assert client_ip_bucket("::ffff:203.0.113.7", ipv6_prefix_length=_DEFAULT_PREFIX) == "203.0.113.7"


def test_two_ipv6_addresses_in_the_same_block_share_one_bucket() -> None:
    # Two addresses in the same /64, the second written in capitals with its zeros in full:
    # the same caller, however they write their address.
    first = client_ip_bucket("2001:db8:1:2::1", ipv6_prefix_length=_DEFAULT_PREFIX)
    second = client_ip_bucket("2001:DB8:1:2:0:0:0:FFFF", ipv6_prefix_length=_DEFAULT_PREFIX)

    assert first == "2001:db8:1:2::/64"
    assert second == first


def test_ipv6_addresses_in_different_blocks_get_different_buckets() -> None:
    # The fourth group differs (2 and 3), so these are two different /64 blocks: two callers.
    first = client_ip_bucket("2001:db8:1:2::1", ipv6_prefix_length=_DEFAULT_PREFIX)
    second = client_ip_bucket("2001:db8:1:3::1", ipv6_prefix_length=_DEFAULT_PREFIX)

    assert first != second


def test_the_prefix_length_decides_the_size_of_the_block() -> None:
    # With 56, the block is the first 56 bits: 2001:0db8:0001:02 here, so the last two hex
    # digits of the fourth group (ff) fall outside it and are zeroed.
    assert client_ip_bucket("2001:db8:1:2ff::1", ipv6_prefix_length=56) == "2001:db8:1:200::/56"


@pytest.mark.parametrize("address", ["testclient", "unix:", "not-an-address", ""])
def test_anything_that_is_not_an_ip_address_shares_one_unknown_bucket(address: str) -> None:
    # Decision 29, from the D1 research notes: uvicorn doesn't check that the caller's address is
    # an IP address (a Unix socket gives "unix:", Starlette's test client "testclient"). Such text
    # all lands in one shared bucket, so nobody gets a fresh, empty count by sending different
    # text. When it happens in production, everyone behind the misconfiguration is limited
    # together: loud, and it points straight at the proxy settings.
    assert client_ip_bucket(address, ipv6_prefix_length=_DEFAULT_PREFIX) == "unknown"


# Step 1g: the login route, the sign-up route and the request-limit middleware all start from a
# request, not from an address, so request_client_ip_bucket reads the address off the request and
# hands it to client_ip_bucket. The address on the request is the one uvicorn's
# ProxyHeadersMiddleware already settled (Step 0a), the same `$remote_addr` nginx would log.


def _connection(client: tuple[str, int] | None) -> HTTPConnection:
    # A request as Starlette sees it, built from the ASGI "scope" uvicorn hands every app: just the
    # caller's address and port, which is all request_client_ip_bucket reads. With client=None the
    # scope has no "client" entry, as when the server can't tell who connected.
    scope: dict[str, object] = {"type": "http", "headers": []}
    if client is not None:
        scope["client"] = client
    return HTTPConnection(scope)


def test_a_request_is_counted_by_its_callers_bucket() -> None:
    # The same rules as client_ip_bucket: an IPv6 caller is counted by their /64 block.
    connection = _connection(("2001:db8:1:2::1", 51234))

    assert request_client_ip_bucket(connection, ipv6_prefix_length=_DEFAULT_PREFIX) == "2001:db8:1:2::/64"


def test_a_request_with_no_caller_address_is_counted_as_unknown() -> None:
    # No address at all joins the one shared "unknown" bucket (Decision 29), never a bucket of its own.
    connection = _connection(None)

    assert request_client_ip_bucket(connection, ipv6_prefix_length=_DEFAULT_PREFIX) == UNKNOWN_CALLER
