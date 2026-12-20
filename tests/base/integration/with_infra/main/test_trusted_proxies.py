"""
Which caller does the app believe is on the other end? (docs/plans/17-security.md, Step 0a)

Behind a reverse proxy (our own nginx, a cloud load balancer), every connection the app sees
comes from the proxy, so the proxy writes the real caller's address into the X-Forwarded-For
header, like a forwarded email naming the original sender in its body. But that header is just
text: anyone talking to the app directly can type one. If the app believed it from anyone, an
attacker could claim a fresh address on every request and never hit a per-IP rate limit
(threat SEC.D1.T5).

So the app may believe X-Forwarded-For only from the proxies named in APP_TRUSTED_PROXIES, its
guest list. These tests build the real entrypoint, make_app_with_public_api (the one
docker-entrypoint.sh starts), pretend to connect from a chosen address, and read back which
caller address the app settled on: the address every per-IP limit in plan 17 will count against.
"""

import httpx2
import pytest
from fastapi import FastAPI, Request

from app.base.main.config.settings import AppSettings
from app.base.main.run_public_api import make_app_with_public_api

# SEC.D1.AT.J1.A2, an abuse case: an attacker tries one common password against many usernames,
# so that at least one account falls. Its criterion this file proves: the IP address is read only
# as plan 17's D1 defines it, so a forged X-Forwarded-For header changes nothing.
pytestmark = pytest.mark.story("SEC.D1.AT.J1.A2")

# Made-up addresses for the parts in each story. The 10.x one is a private address, the kind a
# proxy has inside a Docker or cloud network; the others come from the ranges reserved for
# documentation (RFC 5737), so they can never belong to a real machine.
OUR_PROXY = "10.0.0.1"  # the proxy we trust, e.g. our nginx container
REAL_CLIENT = "203.0.113.7"  # a genuine user somewhere on the internet
STRANGER = "198.51.100.9"  # someone reaching the app directly, not through our proxy
FORGED = "1.2.3.4"  # an address an attacker types into X-Forwarded-For

CLIENT_ADDRESS_PATH = "/test-only/client-address/"


def _make_app(*, trusted_proxies: str) -> FastAPI:
    """
    The real entrypoint, with APP_TRUSTED_PROXIES set as the test needs, plus one throwaway
    route on this test's app only. The route answers with the caller's address as the app sees
    it (request.client.host), which is exactly what a rate limiter will read. Nothing about the
    route reaches the real app; it only lets the test look inside.
    """
    app = make_app_with_public_api(app_settings=AppSettings(DEBUG_MODE=False, TRUSTED_PROXIES=trusted_proxies))

    @app.get(CLIENT_ADDRESS_PATH, include_in_schema=False)
    async def client_address(request: Request) -> dict[str, str | None]:
        return {"client_host": request.client.host if request.client else None}

    return app


async def _caller_the_app_sees(app: FastAPI, *, connecting_from: str, x_forwarded_for: str | None) -> str | None:
    """
    Sends one request as if from the machine at `connecting_from` (the test client's `client`
    option sets the connection's own address, the one the app sees without any header), with
    the given X-Forwarded-For header if any, and returns the caller address the app settled on.
    """
    headers = {"X-Forwarded-For": x_forwarded_for} if x_forwarded_for is not None else {}
    async with httpx2.AsyncClient(
        transport=httpx2.ASGITransport(app=app, client=(connecting_from, 51000)),
        base_url="http://test",
    ) as client:
        response = await client.get(CLIENT_ADDRESS_PATH, headers=headers)
    assert response.status_code == 200
    client_host: str | None = response.json()["client_host"]
    return client_host


async def test_a_trusted_proxy_is_believed_about_the_real_caller() -> None:
    # Like nginx forwarding a real user's request: the connection comes from our own proxy,
    # which is on the guest list, so the address it wrote down is the caller.
    app = _make_app(trusted_proxies=OUR_PROXY)

    seen = await _caller_the_app_sees(app, connecting_from=OUR_PROXY, x_forwarded_for=REAL_CLIENT)

    assert seen == REAL_CLIENT


async def test_a_forged_header_from_a_stranger_changes_nothing() -> None:
    # The attack: someone talks to the app directly and types a made-up X-Forwarded-For,
    # hoping to look like someone new. They aren't on the guest list, so the header is ignored
    # and the app keeps the address of the connection itself.
    app = _make_app(trusted_proxies=OUR_PROXY)

    seen = await _caller_the_app_sees(app, connecting_from=STRANGER, x_forwarded_for=FORGED)

    assert seen == STRANGER


async def test_with_an_empty_guest_list_no_header_is_believed() -> None:
    # The default (APP_TRUSTED_PROXIES empty) means "nothing sits in front of me": even a
    # request from an address that would be a proxy elsewhere gets no trust, because nobody was
    # named on purpose.
    app = _make_app(trusted_proxies="")

    seen = await _caller_the_app_sees(app, connecting_from=OUR_PROXY, x_forwarded_for=REAL_CLIENT)

    assert seen == OUR_PROXY


async def test_a_fake_address_the_client_put_first_in_the_chain_is_skipped() -> None:
    # The sneakier attack: the attacker sends their own X-Forwarded-For through our proxy, and
    # the proxy, as proxies do, adds the address it really saw to the end of the list:
    # "1.2.3.4, 203.0.113.7". Everything to the left of what our proxy added could have been
    # typed by the client, so the app reads from the right and takes the first address that
    # isn't one of our proxies: the one our proxy actually saw.
    app = _make_app(trusted_proxies=OUR_PROXY)

    seen = await _caller_the_app_sees(app, connecting_from=OUR_PROXY, x_forwarded_for=f"{FORGED}, {REAL_CLIENT}")

    assert seen == REAL_CLIENT
