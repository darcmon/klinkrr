from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from backend.routers import oauth


def account(*, google_sub=None, microsoft_sub=None):
    return SimpleNamespace(
        id=uuid4(), email="a@example.com",
        google_sub=google_sub, microsoft_sub=microsoft_sub,
    )


async def sign_in(user, monkeypatch, *, email_verified=True):
    """Google sign-in with an unseen sub whose email matches `user`."""
    db = MagicMock(spec=AsyncSession)
    db.execute.side_effect = [
        MagicMock(scalar_one_or_none=MagicMock(return_value=None)),  # no sub match
        MagicMock(scalar_one_or_none=MagicMock(return_value=user)),  # email match
    ]
    log = AsyncMock()
    monkeypatch.setattr(oauth.audit_service, "log", log)
    result = await oauth._find_or_onboard(
        "google", "new-sub", "a@example.com", email_verified, db
    )
    return result, log


@pytest.mark.asyncio
async def test_a_verified_email_claims_a_never_used_account(monkeypatch):
    user = account()
    result, log = await sign_in(user, monkeypatch)
    assert result is user
    assert user.google_sub == "new-sub"
    assert log.await_args.kwargs["action"] == "sign_in_method_linked"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("user", "email_verified"),
    [
        (account(), False),  # provider doesn't vouch for the email
        (account(microsoft_sub="ms-sub"), True),  # already signs in with Microsoft
        (account(google_sub="other-sub"), True),  # already linked to another Google account
    ],
)
async def test_refuses_to_attach_to_an_unproven_or_used_account(user, email_verified, monkeypatch):
    before = (user.google_sub, user.microsoft_sub)
    with pytest.raises(oauth.LinkRequired):
        await sign_in(user, monkeypatch, email_verified=email_verified)
    assert (user.google_sub, user.microsoft_sub) == before


def test_only_explicit_provider_signals_count_as_verified():
    assert oauth.provider_verified_email("google", {"email_verified": True})
    assert not oauth.provider_verified_email("google", {"email_verified": "true"})
    assert not oauth.provider_verified_email("google", {})
    # Microsoft's email claim alone is never trusted.
    assert not oauth.provider_verified_email("microsoft", {"email": "a@example.com"})
    assert oauth.provider_verified_email("microsoft", {"xms_edov": True})
    assert oauth.provider_verified_email("microsoft", {"xms_edov": "1"})
    assert oauth.provider_verified_email("microsoft", {"xms_edov": "true"})


@pytest.mark.parametrize("domain", sorted(oauth.MICROSOFT_CONSUMER_DOMAINS))
def test_microsoft_personal_msa_consumer_domains_are_verified(domain):
    assert oauth.provider_verified_email(
        "microsoft",
        {"tid": oauth.MICROSOFT_MSA_TENANT_ID, "email": f"User@{domain.upper()}"},
    )


def test_microsoft_msa_third_party_domain_and_entra_without_edov_are_not_verified():
    # Personal MSA account using a non-Microsoft domain (e.g. gmail.com) must not auto-link.
    assert not oauth.provider_verified_email(
        "microsoft",
        {"tid": oauth.MICROSOFT_MSA_TENANT_ID, "email": "user@gmail.com"},
    )
    # Entra tenant without xms_edov is still untrusted even if email ends in outlook.com.
    assert not oauth.provider_verified_email(
        "microsoft",
        {"tid": "11111111-1111-1111-1111-111111111111", "email": "user@outlook.com"},
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(("taken", "created"), [(None, True), ((uuid4(),), False)])
async def test_self_serve_creates_an_account_unless_one_already_exists(taken, created, monkeypatch):
    monkeypatch.setattr(oauth.settings, "google_self_serve_enabled", True)
    db = MagicMock(spec=AsyncSession)
    no_match = MagicMock(scalar_one_or_none=MagicMock(return_value=None))
    db.execute.side_effect = [no_match, no_match, MagicMock(first=MagicMock(return_value=taken))]
    log = AsyncMock()
    monkeypatch.setattr(oauth.audit_service, "log", log)

    user = await oauth._find_or_onboard("google", "sub-1", "new@example.com", True, db, "New Person")

    assert (user is not None) == created
    if created:
        assert (user.email, user.google_sub, user.display_name) == ("new@example.com", "sub-1", "New Person")
        assert log.await_args.kwargs["action"] == "account_created"


@pytest.mark.asyncio
async def test_self_serve_refuses_an_unverified_email(monkeypatch):
    monkeypatch.setattr(oauth.settings, "google_self_serve_enabled", True)
    db = MagicMock(spec=AsyncSession)
    no_match = MagicMock(scalar_one_or_none=MagicMock(return_value=None))
    db.execute.side_effect = [no_match, no_match]

    with pytest.raises(oauth.UnverifiedEmail):
        await oauth._find_or_onboard("google", "sub-1", "new@example.com", False, db)
    db.add.assert_not_called()
