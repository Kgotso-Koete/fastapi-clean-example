"""
The debug error route is gone (docs/plans/17-security.md, Step 3a).

SEC.D3.AT.J1.A1, an abuse case: an attacker wants to call `/debug/test-error/` in production, so
that they can crash requests on demand and flood the alert emails. The route raised an error on
purpose, in every environment, to test alerting (docs/plans/2-observability.md), and its own
docstring asked to be removed once that was tested. It's deleted, so it answers 404 like any route
that doesn't exist. Alerting stays testable in development through the original author's
`/http_error/`, which exists only with APP_DEBUG_MODE=true, and production refuses to start with
that (Step 0b).
"""

import httpx2
import pytest

pytestmark = pytest.mark.story("SEC.D3.AT.J1.A1")


async def test_the_debug_error_route_answers_404(it_client: httpx2.AsyncClient) -> None:
    response = await it_client.get("/debug/test-error/")

    assert response.status_code == 404
