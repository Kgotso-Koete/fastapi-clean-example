"""
Which "caller" a request counts against, for the per-IP abuse limits (docs/plans/17-security.md,
Step 1a; the "IP address" definition in the first amber row of D1 in
docs/plans/user-stories/17-security-user-stories.md).

When nginx rate-limits with `limit_req_zone $binary_remote_addr`, every address gets its own
counter. That works for IPv4, where a home or an office usually has one public address. IPv6 is
different: an internet provider hands one connection a whole block of addresses, usually a /64
(18 quintillion of them), so one attacker on one laptop can send every request from a fresh
address and a per-address counter never fills up. So an IPv6 caller is counted by their block,
the first 64 bits by default: like counting a whole street, not each house number the attacker
can repaint.

The one place that decides this. Every per-IP limit (login, sign-up, requests) calls this
function, so they all agree on who a caller is. The address it's given is the one Step 0a's
trusted-proxy rule already settled (`request.client.host`), so a forged X-Forwarded-For header
never reaches here.
"""

from ipaddress import IPv6Address, IPv6Network, ip_address
from typing import NewType

from starlette.requests import HTTPConnection

# The one bucket every caller whose address isn't an IP address shares (docs/plans/17-security.md,
# Decision 29). Later steps use it too when a request has no client address at all.
UNKNOWN_CALLER = "unknown"

# RATE_LIMIT_IPV6_PREFIX_LENGTH, handed to the routes by the DI container (RateLimitProvider), as
# CookieName hands them COOKIE_NAME: the import contracts keep inbound code from reading main's
# settings directly, so main passes in just the one value a route needs.
Ipv6PrefixLength = NewType("Ipv6PrefixLength", int)


def client_ip_bucket(address: str, *, ipv6_prefix_length: int) -> str:
    """
    Turns the caller's address into the key their requests are counted under:
    - an IPv4 address is its own key, unchanged;
    - an IPv4 address written in IPv6 form (`::ffff:203.0.113.7`, how a dual-stack server
      reports an IPv4 caller) is turned back into IPv4, so that caller has one counter, not two;
    - an IPv6 address is counted by its network block, `ipv6_prefix_length` bits long, written
      like `2001:db8:1:2::/64`;
    - anything that isn't an IP address (`unix:` from a Unix socket, `testclient` from Starlette's
      test client) goes into one shared bucket, UNKNOWN_CALLER (Decision 29).
    """
    # 1. Not an IP address at all: the one shared "unknown" bucket. uvicorn doesn't check that the
    #    caller's address is an IP address, so this text is never trusted as a key: if it could
    #    vary from request to request, every variation would get a fresh, empty count. Shared,
    #    everyone behind a misconfigured proxy is limited together, which is loud and points
    #    straight at the proxy settings (the D1 research notes).
    #    ip_address() reads the text, works out whether it's IPv4 or IPv6, and tidies how it's
    #    written, so 2001:DB8:1:2:0:0:0:FFFF and 2001:db8:1:2::ffff come out as the same address.
    try:
        parsed = ip_address(address)
    except ValueError:
        return UNKNOWN_CALLER

    # 2. IPv4: its own bucket.
    if not isinstance(parsed, IPv6Address):
        return str(parsed)

    # 3. IPv4 written in IPv6 form (::ffff:203.0.113.7): back to plain IPv4, so the caller shares
    #    the counter of their plain IPv4 form. ipv4_mapped is None for any other IPv6 address.
    if parsed.ipv4_mapped is not None:
        return str(parsed.ipv4_mapped)

    # 4. IPv6: the block it belongs to, the same as writing 2001:db8:1:2::1/64 in an nginx
    #    `allow` line. strict=False zeroes the bits after the prefix, instead of refusing an
    #    address that isn't the block's first one. Written as text, it's 2001:db8:1:2::/64.
    return str(IPv6Network((parsed, ipv6_prefix_length), strict=False))


def request_client_ip_bucket(connection: HTTPConnection, *, ipv6_prefix_length: int) -> str:
    """
    The bucket of whoever sent this request (Step 1g): the login route, the sign-up route and the
    request-limit middleware all start from a request, so they read the caller the same way here.

    `connection.client` is the caller's address as uvicorn's ProxyHeadersMiddleware left it
    (Step 0a), like nginx's `$remote_addr` after its `real_ip` rules. When the server can't tell
    who connected it's None, and the request joins the shared UNKNOWN_CALLER bucket. A Request is
    an HTTPConnection, so routes pass theirs straight in.
    """
    address = connection.client.host if connection.client else UNKNOWN_CALLER
    return client_ip_bucket(address, ipv6_prefix_length=ipv6_prefix_length)
