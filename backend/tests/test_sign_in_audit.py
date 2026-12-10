from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest
from authlib.integrations.base_client import OAuthError

from backend.routers import oauth


async def callback(monkeypatch, *, userinfo=None, user=None, find_error=None, token_error=None):
    """Run the Google callback with the provider and lookup faked; return (response, audit log mock)."""
    client = MagicMock()
    client.authorize_access_token = AsyncMock(
        return_value={"userinfo": userinfo}, side_effect=token_error
    )
    monkeypatch.setattr(oauth.oauth, "create_client", lambda name: client)
    find = AsyncMock(return_value=user, side_effect=find_error)
    monkeypatch.setattr(oauth, "_find_or_onboard", find)
    monkeypatch.setattr(oauth, "get_profile_picture", AsyncMock(return_value=None))
    monkeypatch.setattr(oauth, "create_user_token", lambda u: "jwt")
    log = AsyncMock()
    monkeypatch.setattr(oauth.audit_service, "log", log)
    response = await oauth._handle_callback("google", MagicMock(), AsyncMock())
    return response, log


@pytest.mark.asyncio
async def test_a_successful_sign_in_is_audited(monkeypatch):
    user = SimpleNamespace(id=uuid4(), email="a@example.com")
    info = {"sub": "s", "email": "A@example.com", "email_verified": True}
    response, log = await callback(monkeypatch, userinfo=info, user=user)

    assert "/auth/callback?token=jwt" in response.headers["location"]
    entry = log.await_args.kwargs
    assert (entry["action"], entry["entity_id"], entry["details"]) == (
        "sign_in", user.id, {"provider": "google"},
    )


INFO = {"sub": "s", "email": "A@example.com"}


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("userinfo", "find_error", "reason", "error", "email"),
    [
        ({"sub": "s"}, None, "missing_claims", "provider", None),
        (INFO, oauth.LinkRequired, "link_required", "link_required", "a@example.com"),
        (INFO, oauth.UnverifiedEmail, "unverified_email", "unverified_email", "a@example.com"),
        (INFO, None, "unauthorized", "unauthorized", "a@example.com"),
    ],
)
async def test_a_refused_sign_in_is_audited(monkeypatch, userinfo, find_error, reason, error, email):
    response, log = await callback(monkeypatch, userinfo=userinfo, find_error=find_error)

    assert response.headers["location"].endswith(f"/login?error={error}")
    entry = log.await_args.kwargs
    assert (entry["action"], entry["entity_id"]) == ("sign_in_failed", None)
    assert entry["details"] == {"provider": "google", "reason": reason, "email": email}


@pytest.mark.asyncio
async def test_a_provider_error_is_audited_instead_of_crashing(monkeypatch):
    error = OAuthError(error="access_denied")
    response, log = await callback(monkeypatch, token_error=error)

    assert response.headers["location"].endswith("/login?error=provider")
    assert log.await_args.kwargs["details"] == {
        "provider": "google", "reason": "provider_error",
        "email": None, "code": "access_denied",
    }
