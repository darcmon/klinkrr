from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import httpx
import pytest
from fastapi import FastAPI, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from backend.dependencies import get_db
from backend.models.file_version import FileVersion
from backend.routers import public
from backend.services.cache_service import CacheService


@pytest.mark.asyncio
async def test_cached_file_without_storage_key_is_unavailable(monkeypatch):
    cache = CacheService()
    cache._ttl = 60
    cache.set(
        slug="handbook",
        version_id=uuid4(),
        s3_key=None,
        content_type="application/pdf",
        original_filename="handbook.pdf",
    )
    monkeypatch.setattr(public, "cache_service", cache)
    monkeypatch.setattr(public.audit_service, "log", AsyncMock())
    stream_file = MagicMock()
    monkeypatch.setattr(public.file_service, "stream_file", stream_file)

    with pytest.raises(HTTPException) as error:
        await public.serve_legacy_location(
            "handbook", MagicMock(), MagicMock(spec=AsyncSession)
        )

    assert error.value.status_code == 503
    assert error.value.detail == "File is unavailable"
    stream_file.assert_not_called()


@pytest.mark.parametrize(
    ("path", "cache_key"),
    [
        ("/handbook", "handbook"),
        ("/organomic/handbook", "organomic/handbook"),
        ("/@sam/handbook", "@sam/handbook"),
    ],
)
@pytest.mark.asyncio
async def test_approved_link_redirects_and_uses_cache(monkeypatch, path, cache_key):
    url = "https://example.com/handbook?lang=en#intro"
    version = SimpleNamespace(
        id=uuid4(),
        kind="link",
        status="approved",
        deleted_at=None,
        link_url=url,
        link_mode="redirect",
        s3_key=None,
        content_type=None,
        original_filename=None,
    )
    location = SimpleNamespace(
        organization_id=uuid4(),
        current_approved_version_id=version.id,
    )

    db = MagicMock(spec=AsyncSession)
    query_result = MagicMock()
    query_result.scalar_one_or_none.return_value = location
    db.execute.return_value = query_result
    db.get.return_value = version

    cache = CacheService()
    cache._ttl = 60
    monkeypatch.setattr(public, "cache_service", cache)

    audit_log = AsyncMock()
    monkeypatch.setattr(public.audit_service, "log", audit_log)

    stream_file = MagicMock()
    monkeypatch.setattr(public.file_service, "stream_file", stream_file)

    app = FastAPI()
    app.include_router(public.router)
    app.dependency_overrides[get_db] = lambda: db

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(
        transport=transport,
        base_url="http://test",
        follow_redirects=False,
    ) as client:
        first = await client.get(path)

        assert cache.get(cache_key) is not None

        db.execute.assert_awaited_once()
        db.get.assert_awaited_once_with(FileVersion, version.id)

        db.execute.reset_mock()
        db.get.reset_mock()

        second = await client.get(path)

    for response in (first, second):
        assert response.status_code == 302
        assert response.headers["location"] == url
        assert response.headers["cache-control"] == "no-store"

    db.execute.assert_not_called()
    db.get.assert_not_called()
    stream_file.assert_not_called()
    assert audit_log.await_count == 2


@pytest.mark.parametrize("status", ["pending", "rejected", "superseded"])
@pytest.mark.asyncio
async def test_unapproved_link_is_not_served(monkeypatch, status):
    version = SimpleNamespace(
        id=uuid4(),
        kind="link",
        status=status,
        deleted_at=None,
    )
    location = SimpleNamespace(
        organization_id=uuid4(),
        current_approved_version_id=version.id,
    )

    db = MagicMock(spec=AsyncSession)
    query_result = MagicMock()
    query_result.scalar_one_or_none.return_value = location
    db.execute.return_value = query_result
    db.get.return_value = version

    cache = CacheService()
    monkeypatch.setattr(public, "cache_service", cache)

    audit_log = AsyncMock()
    monkeypatch.setattr(public.audit_service, "log", audit_log)

    stream_file = MagicMock()
    monkeypatch.setattr(public.file_service, "stream_file", stream_file)

    app = FastAPI()
    app.include_router(public.router)
    app.dependency_overrides[get_db] = lambda: db

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(
        transport=transport,
        base_url="http://test",
        follow_redirects=False,
    ) as client:
        response = await client.get("/handbook")

    assert response.status_code == 404
    assert "location" not in response.headers
    assert cache.get("handbook") is None
    stream_file.assert_not_called()
    audit_log.assert_not_called()


@pytest.mark.asyncio
async def test_approved_file_still_streams(monkeypatch):
    version = SimpleNamespace(
        id=uuid4(),
        kind="file",
        status="approved",
        deleted_at=None,
        link_url=None,
        link_mode=None,
        s3_key="uploads/handbook.pdf",
        content_type="application/pdf",
        original_filename="handbook.pdf",
    )
    location = SimpleNamespace(
        organization_id=uuid4(),
        current_approved_version_id=version.id,
    )

    db = MagicMock(spec=AsyncSession)
    query_result = MagicMock()
    query_result.scalar_one_or_none.return_value = location
    db.execute.return_value = query_result
    db.get.return_value = version

    cache = CacheService()
    cache._ttl = 60
    monkeypatch.setattr(public, "cache_service", cache)

    audit_log = AsyncMock()
    monkeypatch.setattr(public.audit_service, "log", audit_log)

    async def fake_stream(s3_key):
        assert s3_key == "uploads/handbook.pdf"
        yield b"example file contents"

    monkeypatch.setattr(public.file_service, "stream_file", fake_stream)

    app = FastAPI()
    app.include_router(public.router)
    app.dependency_overrides[get_db] = lambda: db

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(
        transport=transport,
        base_url="http://test",
        follow_redirects=False,
    ) as client:
        response = await client.get("/handbook")

    assert response.status_code == 200
    assert response.content == b"example file contents"
    assert response.headers["content-type"] == "application/pdf"
    assert response.headers["content-disposition"] == (
        'inline; filename="handbook.pdf"'
    )
    assert "location" not in response.headers
    audit_log.assert_awaited_once()


@pytest.mark.asyncio
async def test_invalidation_during_read_prevents_stale_cache(monkeypatch):
    version = SimpleNamespace(
        id=uuid4(),
        kind="link",
        status="approved",
        deleted_at=None,
        link_url="https://example.com/old",
        link_mode="redirect",
        s3_key=None,
        content_type=None,
        original_filename=None,
    )
    location = SimpleNamespace(
        organization_id=uuid4(),
        current_approved_version_id=version.id,
    )

    cache = CacheService()
    cache._ttl = 60
    monkeypatch.setattr(public, "cache_service", cache)

    db = MagicMock(spec=AsyncSession)
    query_result = MagicMock()
    query_result.scalar_one_or_none.return_value = location

    async def read_location(*args, **kwargs):
        # Simulate an approval clearing the cache during this read.
        cache.invalidate("handbook")
        return query_result

    db.execute.side_effect = read_location
    db.get.return_value = version

    audit_log = AsyncMock()
    monkeypatch.setattr(public.audit_service, "log", audit_log)

    app = FastAPI()
    app.include_router(public.router)
    app.dependency_overrides[get_db] = lambda: db

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(
        transport=transport,
        base_url="http://test",
        follow_redirects=False,
    ) as client:
        response = await client.get("/handbook")

    assert response.status_code == 302
    assert response.headers["location"] == version.link_url
    assert cache.get("handbook") is None
    db.execute.assert_awaited_once()
    audit_log.assert_awaited_once()


@pytest.mark.asyncio
async def test_personal_address_only_serves_active_owners(monkeypatch):
    db = MagicMock(spec=AsyncSession)
    query_result = MagicMock()
    query_result.scalar_one_or_none.return_value = None
    db.execute.return_value = query_result
    monkeypatch.setattr(public, "cache_service", CacheService())

    with pytest.raises(HTTPException) as error:
        await public.serve_personal_location("sam", "menu", MagicMock(), db)

    assert error.value.status_code == 404
    sql = str(db.execute.call_args.args[0])
    assert "admin_users.profile_slug" in sql
    assert "admin_users.is_active" in sql
