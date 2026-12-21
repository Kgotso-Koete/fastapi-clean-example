"""
The cookie app's own FastAPI class, which declares the CSRF header in its OpenAPI document
(docs/plans/17-security.md, Step 2c; Decision 58; SEC.D2.AT.J1.A2).

FastAPI builds the document from the routes the first time it's asked for, keeps it, and builds it
again from scratch whenever a route is added later. The class adds the header each time FastAPI
builds it, so the header can't quietly go missing from the published contract; that's why it was
chosen over editing the document once at the end of make_app (Decision 58).

What the header declaration itself looks like is proven in
tests/base/unit/inbound/http/csrf/test_openapi.py; these tests prove the class applies it.
"""

import pytest

from app.base.inbound.http.csrf.openapi import CSRF_SECURITY_SCHEME
from app.base.main.csrf import CsrfDocumentedFastAPI

pytestmark = pytest.mark.story("SEC.D2.AT.J1.A2")


def test_the_document_declares_the_header_on_a_write() -> None:
    app = CsrfDocumentedFastAPI()

    @app.post("/things/")
    async def create_thing() -> None: ...

    document = app.openapi()

    assert document["paths"]["/things/"]["post"]["security"] == [{CSRF_SECURITY_SCHEME: []}]
    assert CSRF_SECURITY_SCHEME in document["components"]["securitySchemes"]


def test_a_route_added_after_the_document_was_built_gets_the_header_too() -> None:
    # FastAPI rebuilds the document when the routes change; the header is declared again.
    app = CsrfDocumentedFastAPI()

    @app.post("/things/")
    async def create_thing() -> None: ...

    app.openapi()

    @app.delete("/things/")
    async def delete_things() -> None: ...

    document = app.openapi()

    assert document["paths"]["/things/"]["delete"]["security"] == [{CSRF_SECURITY_SCHEME: []}]


def test_it_is_still_a_fastapi_app_in_every_other_way() -> None:
    # Only the document changes: the settings make_app passes are FastAPI's own.
    app = CsrfDocumentedFastAPI(title="the-title", docs_url=None)

    assert app.openapi()["info"]["title"] == "the-title"
    assert app.docs_url is None
