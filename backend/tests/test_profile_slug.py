from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from backend.db.session import get_db
from backend.dependencies import get_current_admin
from backend.routers import auth


def admin_with(profile_slug):
    return SimpleNamespace(
        id=uuid4(), email="a@example.com", display_name="A", avatar_url=None,
        password_hash=None, microsoft_sub=None, google_sub="google-sub",
        profile_slug=profile_slug,
    )


async def claim(admin, slug, monkeypatch, *, flush_error=None):
    """POST a claim; returns (response, db, audit log mock)."""
    db = MagicMock(spec=AsyncSession)
    db.flush.side_effect = flush_error
    log = AsyncMock()
    monkeypatch.setattr(auth.audit_service, "log", log)
    monkeypatch.setattr(auth, "load_memberships", AsyncMock(return_value=[]))
    app = FastAPI()
    app.include_router(auth.router)
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_current_admin] = lambda: admin
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.post("/admin/me/profile-slug", json={"profile_slug": slug})
    return response, db, log


@pytest.mark.asyncio
@pytest.mark.parametrize(("slug", "code"), [("Not Valid", "slug_invalid"), ("admin", "slug_reserved")])
async def test_rejects_invalid_and_reserved_addresses(slug, code, monkeypatch):
    response, db, _ = await claim(admin_with(None), slug, monkeypatch)
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == code
    db.flush.assert_not_awaited()


@pytest.mark.asyncio
async def test_first_claim_is_saved_and_audited_and_a_retry_succeeds(monkeypatch):
    admin = admin_with(None)
    response, _, log = await claim(admin, "alex", monkeypatch)
    assert response.status_code == 200
    assert response.json()["profile_slug"] == "alex"
    assert log.await_args.kwargs["action"] == "profile_slug_claimed"

    retry, db, log = await claim(admin, "alex", monkeypatch)
    assert retry.status_code == 200
    db.flush.assert_not_awaited()
    log.assert_not_awaited()


@pytest.mark.asyncio
async def test_a_claimed_address_never_changes(monkeypatch):
    response, db, _ = await claim(admin_with("alex"), "alexander", monkeypatch)
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "profile_slug_permanent"
    db.flush.assert_not_awaited()


@pytest.mark.asyncio
async def test_an_address_held_by_someone_else_is_taken(monkeypatch):
    taken = IntegrityError("INSERT", {}, Exception("duplicate key"))
    response, _, log = await claim(admin_with(None), "alex", monkeypatch, flush_error=taken)
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "slug_taken"
    log.assert_not_awaited()
