"""
Declaring the CSRF header in the OpenAPI document (docs/plans/17-security.md, Step 2c; Decisions 57
and 58; SEC.D2.AT.J1.A2).

SEC.D2.AT.J1.A2, an abuse case: an attacker wants to make a logged-in user's browser change their
account from the attacker's own site. It's stopped by a CSRF token every write must carry in the
`X-CSRF-Token` header. The backend sets that contract (Decision 57), so its published description,
the OpenAPI document at /openapi.json, must say so too. Swagger UI reads the document to know what
to send: a header declared as a "security scheme" gets a box in its Authorize dialog, and Swagger
then sends it on every request that lists the scheme. Client generators read the same document.

In OpenAPI, an operation's `security` is a list of choices, and each choice is a set of things to
send together: `[{"A": [], "B": []}]` means "send A and B", while `[{"A": []}, {"B": []}]` means
"send A or B". A write that already needs the session cookie needs the CSRF header as well, so the
header joins each existing choice rather than becoming a choice of its own.

These tests run the function on small hand-written documents, shaped like the ones FastAPI builds.
"""

from typing import Any

import pytest

from app.base.inbound.http.csrf.openapi import CSRF_SECURITY_SCHEME, declare_csrf_header

pytestmark = pytest.mark.story("SEC.D2.AT.J1.A2")

# FastAPI's own name for the session cookie's scheme, as in the cookie app's document.
_COOKIE_SCHEME = "APIKeyCookie"


def _document(paths: dict[str, Any], components: dict[str, Any] | None = None) -> dict[str, Any]:
    """A minimal OpenAPI document with these paths."""
    document: dict[str, Any] = {"openapi": "3.1.0", "info": {"title": "test", "version": "0"}, "paths": paths}
    if components is not None:
        document["components"] = components
    return document


def test_the_header_is_declared_as_a_security_scheme() -> None:
    # What Swagger UI shows in its Authorize dialog: a box for the X-CSRF-Token header.
    document = _document({}, components={"securitySchemes": {_COOKIE_SCHEME: {"type": "apiKey"}}})

    declare_csrf_header(document)

    scheme = document["components"]["securitySchemes"][CSRF_SECURITY_SCHEME]
    assert scheme["type"] == "apiKey"
    assert scheme["in"] == "header"
    assert scheme["name"] == "X-CSRF-Token"
    # It says where a token comes from, so a reader of the docs page can get one.
    assert "/api/v1/account/csrf-token/" in scheme["description"]
    # The schemes already there are kept.
    assert _COOKIE_SCHEME in document["components"]["securitySchemes"]


def test_a_document_without_components_gets_them() -> None:
    document = _document({"/login/": {"post": {}}})

    declare_csrf_header(document)

    assert CSRF_SECURITY_SCHEME in document["components"]["securitySchemes"]


@pytest.mark.parametrize("method", ["post", "put", "patch", "delete"])
def test_a_write_that_needs_nothing_else_needs_the_header(method: str) -> None:
    # Logging in or signing up: no session cookie yet, but the CSRF header is still needed.
    document = _document({"/login/": {method: {}}})

    declare_csrf_header(document)

    assert document["paths"]["/login/"][method]["security"] == [{CSRF_SECURITY_SCHEME: []}]


def test_a_write_that_needs_the_session_cookie_needs_the_header_as_well() -> None:
    # Changing a password: the cookie AND the header, in one choice, never one or the other.
    document = _document({"/password/": {"put": {"security": [{_COOKIE_SCHEME: []}]}}})

    declare_csrf_header(document)

    assert document["paths"]["/password/"]["put"]["security"] == [{_COOKIE_SCHEME: [], CSRF_SECURITY_SCHEME: []}]


@pytest.mark.parametrize("method", ["get", "head", "options", "trace"])
def test_a_read_is_left_alone(method: str) -> None:
    # Reads change nothing, so the middleware asks no token of them, and the document says the same.
    document = _document({"/profile/": {method: {"security": [{_COOKIE_SCHEME: []}]}}})

    declare_csrf_header(document)

    assert document["paths"]["/profile/"][method]["security"] == [{_COOKIE_SCHEME: []}]


def test_a_path_items_other_fields_are_left_alone() -> None:
    # A path can carry fields that aren't operations, such as parameters shared by its operations.
    parameters = [{"name": "user_id", "in": "path"}]
    document = _document({"/users/{user_id}/": {"parameters": parameters, "post": {}}})

    declare_csrf_header(document)

    assert document["paths"]["/users/{user_id}/"]["parameters"] == parameters


def test_declaring_twice_changes_nothing_more() -> None:
    # FastAPI hands back the same stored document on every request for /openapi.json, so the
    # declaration may run on a document that already has it.
    document = _document({"/password/": {"put": {"security": [{_COOKIE_SCHEME: []}]}}})

    declare_csrf_header(document)
    declare_csrf_header(document)

    assert document["paths"]["/password/"]["put"]["security"] == [{_COOKIE_SCHEME: [], CSRF_SECURITY_SCHEME: []}]
