"""
A test client that follows the CSRF contract, as a frontend does (docs/plans/17-security.md,
Step 2c; Decisions 56 and 57).

The backend sets the contract and every client follows it:
1. GET /api/v1/account/csrf-token/ for a token;
2. send it in the X-CSRF-Token header on every request;
3. when a response carries a fresh one in its own X-CSRF-Token header (logging in or out), switch
   to that one.

follow_csrf_contract does exactly that for an httpx client, once, before a test's first request,
so the suite runs with the CSRF check on and no test has to think about it. Tests about the check
itself (tests/base/integration/with_infra/account/test_csrf.py) use clients without it, so each
step is visible.
"""

from typing import Final

import httpx2

CSRF_TOKEN_ENDPOINT: Final[str] = "/api/v1/account/csrf-token/"
CSRF_HEADER: Final[str] = "X-CSRF-Token"


async def follow_csrf_contract(client: httpx2.AsyncClient) -> None:
    """Fetches a token for `client` and keeps it current from then on, as a frontend does."""
    response = await client.get(CSRF_TOKEN_ENDPOINT)
    assert response.status_code == 200, response.text
    client.headers[CSRF_HEADER] = response.json()["csrf_token"]

    async def take_fresh_token(response: httpx2.Response) -> None:
        fresh = response.headers.get(CSRF_HEADER)
        if fresh:
            client.headers[CSRF_HEADER] = fresh

    client.event_hooks["response"].append(take_fresh_token)
