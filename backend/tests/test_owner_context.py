from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import httpx
import pytest
from fastapi import Depends, FastAPI
from sqlalchemy.ext.asyncio import AsyncSession

from backend import dependencies
from backend.db.session import get_db
from backend.routers import locations, upload


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("headers", "profile_slug", "status", "prefix"),
    [
        ({"X-Owner-Context": "personal"}, "sam", 200, "/@sam"),
        ({"X-Owner-Context": "personal"}, None, 409, None),  # username first
        ({"X-Owner-Context": "personal", "X-Organization-ID": str(uuid4())}, "sam", 400, None),
        ({"X-Owner-Context": "team"}, "sam", 422, None),
        ({}, "sam", 403, None),  # no header, no memberships: never personal
    ],
)
async def test_personal_context_only_when_asked(headers, profile_slug, status, prefix, monkeypatch):
    monkeypatch.setattr(dependencies, "load_memberships", AsyncMock(return_value=[]))
    app = FastAPI()
    app.dependency_overrides[dependencies.get_current_admin] = (
        lambda: SimpleNamespace(id=uuid4(), profile_slug=profile_slug)
    )
    app.dependency_overrides[get_db] = lambda: MagicMock()

    @app.get("/context")
    async def context(owner=Depends(dependencies.get_owner_context)):
        assert not owner.can("manage_members")
        return {"prefix": owner.path_prefix}

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.get("/context", headers=headers)
    assert response.status_code == status
    if prefix:
        assert response.json() == {"prefix": prefix}


@pytest.mark.asyncio
@pytest.mark.parametrize(("method", "path", "body"), [
    ("POST", "/admin/locations", {"slug": "menu", "display_name": "Menu", "approval_required": True}),
    ("PATCH", "/admin/locations/menu", {"approval_required": True}),
])
async def test_personal_locations_refuse_approval(method, path, body):
    admin = SimpleNamespace(id=uuid4(), email="sam@example.com", profile_slug="sam")
    app = FastAPI()
    app.include_router(locations.router)
    app.dependency_overrides[dependencies.get_current_admin] = lambda: admin
    app.dependency_overrides[dependencies.get_owner_context] = (
        lambda: dependencies.personal_context(admin)
    )
    app.dependency_overrides[get_db] = lambda: MagicMock()

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.request(method, path, json=body)
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "personal_approval_unsupported"


@pytest.mark.asyncio
async def test_personal_upload_over_the_storage_limit_stores_nothing(monkeypatch):
    admin = SimpleNamespace(id=uuid4(), email="sam@example.com", profile_slug="sam")
    db = MagicMock(spec=AsyncSession)
    result = MagicMock()
    result.scalar_one_or_none.return_value = SimpleNamespace(id=uuid4(), slug="menu")
    result.scalar_one.return_value = 500 * 1024 * 1024  # already full
    db.execute.return_value = result
    store_file = AsyncMock()
    monkeypatch.setattr(upload.file_service, "upload_file", store_file)

    app = FastAPI()
    app.include_router(upload.router)
    app.dependency_overrides[dependencies.get_current_admin] = lambda: admin
    app.dependency_overrides[dependencies.get_owner_context] = (
        lambda: dependencies.personal_context(admin)
    )
    app.dependency_overrides[get_db] = lambda: db

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.post(
            "/admin/locations/menu/upload",
            files={"file": ("menu.pdf", b"%PDF-1.7 menu", "application/pdf")},
        )
    assert response.status_code == 413
    assert response.json()["detail"]["code"] == "storage_limit_reached"
    store_file.assert_not_awaited()
