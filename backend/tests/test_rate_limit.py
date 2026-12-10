from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import uuid4

import pytest
from fastapi import HTTPException

from backend.rate_limit import RateLimiter
from backend.routers import oauth, upload


def test_allows_up_to_the_limit_per_key_then_recovers_after_the_window():
    now = [0.0]
    limiter = RateLimiter(limit=2, window=60, clock=lambda: now[0])

    assert limiter.allow("ip") and limiter.allow("ip")
    assert not limiter.allow("ip")
    assert limiter.allow("other-ip")  # each key is counted separately

    now[0] = 60.0
    assert limiter.allow("ip")


def test_sign_in_redirects_once_the_ip_is_over_the_limit(monkeypatch):
    monkeypatch.setattr(oauth, "sign_in_limiter", RateLimiter(limit=1, window=60))
    request = MagicMock()
    request.client.host = "203.0.113.7"

    assert oauth._rate_limited(request) is None
    refused = oauth._rate_limited(request)
    assert refused.headers["location"].endswith("/login?error=rate_limited")


def test_submissions_are_limited_per_account(monkeypatch):
    monkeypatch.setattr(upload, "submission_limiter", RateLimiter(limit=1, window=60))
    sam, alex = SimpleNamespace(id=uuid4()), SimpleNamespace(id=uuid4())

    upload._check_submission_rate(sam)
    upload._check_submission_rate(alex)  # someone else isn't affected
    with pytest.raises(HTTPException) as error:
        upload._check_submission_rate(sam)
    assert error.value.status_code == 429
