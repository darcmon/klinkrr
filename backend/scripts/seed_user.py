"""Create or update a local test AdminUser account without going through SSO.

    python -m backend.scripts.seed_user you@example.com
    python -m backend.scripts.seed_user you@example.com --name "Your Name"
    python -m backend.scripts.seed_user you@example.com --org second-org --role owner
    python -m backend.scripts.seed_user you@example.com --deactivate

Creates the user with ``is_active=True`` (or reactivates an existing one) so
the first matching verified SSO sign-in can claim it. Refuses to run in
production.

ponytail: dev-only stand-in for invitations and account provisioning; the
real flows replace it.
"""

import argparse
import asyncio

from sqlalchemy import func, select

from backend.config import get_settings
from backend.db.session import async_session_factory, engine
from backend.models import AdminUser
from backend.models.organization import ROLES
from backend.scripts.seed_org import seed as seed_org_membership
from backend.services.slugs import RESERVED_SLUGS, is_valid_slug


async def seed_user(
    email: str,
    display_name: str | None,
    deactivate: bool,
    microsoft_sub: str | None = None,
    google_sub: str | None = None,
) -> str:
    normalized = email.strip().lower()
    async with async_session_factory() as db:
        user = (
            await db.execute(
                select(AdminUser).where(func.lower(AdminUser.email) == normalized)
            )
        ).scalar_one_or_none()

        if deactivate:
            if user is None:
                return f"No account for {normalized}; nothing to deactivate."
            user.is_active = False
            await db.commit()
            return f"Deactivated {normalized}."

        if user is None:
            user = AdminUser(
                email=normalized,
                display_name=display_name or normalized.split("@", 1)[0],
                is_active=True,
                microsoft_sub=microsoft_sub,
                google_sub=google_sub,
            )
            db.add(user)
            action = "Created"
        else:
            user.is_active = True
            if display_name is not None:
                user.display_name = display_name
            if microsoft_sub is not None:
                user.microsoft_sub = microsoft_sub
            if google_sub is not None:
                user.google_sub = google_sub
            action = "Updated"

        await db.commit()
        return f"{action} {user.email} (id={user.id}, active={user.is_active})."


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("email")
    parser.add_argument("--name", help="display name (defaults to email local-part)")
    parser.add_argument(
        "--org", help="also grant membership in this organization slug"
    )
    parser.add_argument("--role", choices=ROLES, default="owner")
    parser.add_argument("--microsoft-sub", help="optional Microsoft subject ID")
    parser.add_argument("--google-sub", help="optional Google subject ID")
    parser.add_argument(
        "--deactivate", action="store_true", help="deactivate the account instead"
    )
    args = parser.parse_args()

    if get_settings().is_production:
        parser.error("refusing to run in production")
    if args.org and (not is_valid_slug(args.org) or args.org in RESERVED_SLUGS):
        parser.error(
            "org slug must be lowercase letters, numbers and hyphens, and not reserved"
        )

    try:
        print(
            await seed_user(
                args.email,
                args.name,
                args.deactivate,
                microsoft_sub=args.microsoft_sub,
                google_sub=args.google_sub,
            )
        )
        if args.org and not args.deactivate:
            org_name = args.org.replace("-", " ").title()
            print(
                await seed_org_membership(
                    args.email.strip().lower(),
                    args.org,
                    org_name,
                    args.role,
                    remove=False,
                )
            )
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
