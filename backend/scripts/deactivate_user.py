"""Deactivate (or reactivate) an account. Safe to run in production.

    python -m backend.scripts.deactivate_user someone@example.com
    python -m backend.scripts.deactivate_user someone@example.com --reactivate

Takes effect on the account's next request; its personal public pages stop
resolving once the public cache expires. Nothing is deleted.
"""

import argparse
import asyncio

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.db.session import async_session_factory, engine
from backend.models import AdminUser
from backend.services.audit_service import audit_service


async def set_active(db: AsyncSession, email: str, active: bool) -> str:
    normalized = email.strip().lower()
    user = (
        await db.execute(
            select(AdminUser).where(func.lower(AdminUser.email) == normalized)
        )
    ).scalar_one_or_none()
    if user is None:
        return f"No account for {normalized}."

    user.is_active = active
    await audit_service.log(
        db=db,
        action="account_reactivated" if active else "account_deactivated",
        entity_type="admin_user",
        entity_id=user.id,
        actor="operator",  # run from a shell, not by a signed-in person
    )
    await db.commit()
    return f"{'Reactivated' if active else 'Deactivated'} {normalized}."


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("email")
    parser.add_argument("--reactivate", action="store_true")
    args = parser.parse_args()
    try:
        async with async_session_factory() as db:
            print(await set_active(db, args.email, active=args.reactivate))
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
