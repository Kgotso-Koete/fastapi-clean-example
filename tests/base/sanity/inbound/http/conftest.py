from copy import deepcopy
from typing import Any

import pytest
from fastapi import FastAPI

from app.base.inbound.http.public_api.router import make_public_router
from app.base.inbound.http.root_router import make_fastapi_root_router
from app.base.main.config.settings import CookieSettings
from app.base.main.modules import UNITS, collect_routers
from app.base.main.run import document_upload_max_body_bytes, image_upload_max_body_bytes
from app.shared.main.config.settings import StorageSettings


@pytest.fixture(scope="session")
def generated_openapi_documents() -> dict[str, dict[str, Any]]:
    # The OpenAPI document (what /docs renders) of each app this codebase
    # serves, built from its routers alone: no database, settings files or
    # DI container needed. Upstream has only the cookie app; this codebase
    # also serves the public API-key app (mounted at /public), which has
    # request bodies of its own, so both are checked
    # (docs/plans/15-upstream-autumn-2026.md, Step 5, item 10).
    cookie_app = FastAPI()
    cookie_name = CookieSettings().NAME
    # The modules' private routers come from the registry, exactly as make_app builds them, with the
    # same upload limits (docs/plans/12-file-storage.md, Decision 36).
    module_routers = collect_routers(
        unit.make_web_routers(
            cookie_name=cookie_name,
            document_upload_max_body_bytes=document_upload_max_body_bytes(StorageSettings()),
            image_upload_max_body_bytes=image_upload_max_body_bytes(StorageSettings()),
        )
        for unit in UNITS
    )
    cookie_app.include_router(
        make_fastapi_root_router(
            debug_mode=False,
            cookie_name=cookie_name,
            module_routers=module_routers,
            # The upload routes' body limits, as make_app works them out
            # (docs/plans/12-file-storage.md, Decision 29).
            document_upload_max_body_bytes=document_upload_max_body_bytes(StorageSettings()),
            image_upload_max_body_bytes=image_upload_max_body_bytes(StorageSettings()),
        )
    )
    public_api_app = FastAPI()
    public_api_app.include_router(
        make_public_router(module_routers=collect_routers(unit.make_public_routers() for unit in UNITS))
    )
    return {"cookie_app": cookie_app.openapi(), "public_api_app": public_api_app.openapi()}


@pytest.fixture(params=["cookie_app", "public_api_app"])
def openapi_document(
    request: pytest.FixtureRequest,
    generated_openapi_documents: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    # Every test that asks for openapi_document runs once per app (the
    # [cookie_app] and [public_api_app] suffixes in pytest's output). A deep
    # copy, as upstream does, so no test can change the document another sees.
    return deepcopy(generated_openapi_documents[request.param])
