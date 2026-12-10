from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from backend.scripts import deactivate_user


@pytest.mark.asyncio
async def test_deactivating_flips_the_flag_and_audits_it(monkeypatch):
    user = SimpleNamespace(id=uuid4(), is_active=True)
    db = MagicMock(spec=AsyncSession)
    lookup = MagicMock()
    lookup.scalar_one_or_none.return_value = user
    db.execute.return_value = lookup
    log = AsyncMock()
    monkeypatch.setattr(deactivate_user.audit_service, "log", log)

    message = await deactivate_user.set_active(db, " Sam@Example.com ", active=False)

    assert message == "Deactivated sam@example.com."
    assert user.is_active is False
    assert log.await_args.kwargs["action"] == "account_deactivated"
    db.commit.assert_awaited_once()
