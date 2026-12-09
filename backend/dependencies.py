import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from collections.abc import AsyncIterator
from typing import Annotated, Literal

import httpx

from fastapi import Depends, Header, HTTPException, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from jose import JWTError, jwt
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.config import get_settings
from backend.db.session import get_db
from backend.errors import api_error
from backend.models.admin_user import AdminUser
from backend.models.organization import Membership
from backend.permissions import (
    PERSONAL_PERMISSIONS, Permission, permissions_for,
)
from backend.services.web_risk_client import WebRiskClient

ALGORITHM = "HS256"

security = HTTPBearer()


"""
    FastAPI dependency that:
    1. Extracts the JWT from the Authorization header
    2. Verifies the signature and expiration
    3. Looks up the user in the database
    4. Returns the user object (or raises 401)

    Use it in routes like:
        async def my_route(admin: AdminUser = Depends(get_current_admin)):
            # `admin` is the logged-in user
"""


def create_access_token(data: dict) -> str:
    settings = get_settings()
    to_encode = data.copy()
    expire = datetime.now(timezone.utc) + timedelta(
        minutes=settings.access_token_expire_minutes
    )
    to_encode.update({"exp": expire})
    return jwt.encode(to_encode, settings.secret_key, algorithm=ALGORITHM)


def create_user_token(user: AdminUser) -> str:
    # The subject is the user id, not the email, so an email change doesn't
    # invalidate sessions or break the link to the account.
    return create_access_token({"sub": str(user.id)})


async def get_current_admin(
    credentials: HTTPAuthorizationCredentials = Depends(security),
    db: AsyncSession = Depends(get_db),
) -> AdminUser:
    token = credentials.credentials
    settings = get_settings()

    # Step 1: Decode and verify the JWT
    try:
        payload = jwt.decode(token, settings.secret_key, algorithms=[ALGORITHM])
        user_id = uuid.UUID(payload.get("sub") or "")
    except ValueError:
        # Includes tokens issued before the subject became the user id.
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token",
        )
    except JWTError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
        )

    # Step 2: Look up the user in the db
    result = await db.execute(
        select(AdminUser).where(
            AdminUser.id == user_id,
            AdminUser.is_active.is_(True),
        )
    )
    user = result.scalar_one_or_none()

    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User not found or inactive",
        )

    return user


async def load_memberships(
    db: AsyncSession,
    user_id: uuid.UUID,
) -> list[Membership]:
    result = await db.execute(
        select(Membership)
        .where(Membership.user_id == user_id)
        .order_by(Membership.organization_id)
    )
    return list(result.scalars().all())


def select_membership(
    memberships: list[Membership],
    organization_id: uuid.UUID | None,
) -> Membership | None:
    if organization_id is not None:
        for membership in memberships:
            if membership.organization_id == organization_id:
                return membership

        raise api_error(
            403,
            "organization_access_denied",
            "You don't have access to this organization.",
        )

    if len(memberships) == 1:
        return memberships[0]

    return None


async def get_current_membership(
    admin: AdminUser = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db),
    organization_id: Annotated[
        uuid.UUID | None, Header(alias="X-Organization-ID")
    ] = None,
) -> Membership:
    """The signed-in user's membership, with its organization loaded.

    Looked up on every request rather than stored in the JWT, so role changes
    apply immediately.
    """
    memberships = await load_memberships(db, admin.id)
    membership = select_membership(memberships, organization_id)
    if membership is not None:
        return membership
    if not memberships:
        raise api_error(
            403,
            "organization_membership_required",
            "You are not a member of any organization.",
        )
    raise api_error(
        409,
        "organization_selection_required",
        "Select an organization to continue.",
    )


@dataclass(frozen=True)
class OwnerContext:
    """Who a request acts for: an organization, or the signed-in person."""
    organization_id: uuid.UUID | None
    owner_user_id: uuid.UUID | None
    path_prefix: str  # public addresses start here: "/cedar-hall" or "/@sam"
    permissions: frozenset[Permission]
    allow_self_approval: bool

    @property
    def owner(self) -> dict:
        """Keyword arguments for the scoping and slug helpers."""
        return {"organization_id": self.organization_id,
                "owner_user_id": self.owner_user_id}

    def can(self, permission: Permission) -> bool:
        return permission in self.permissions


def organization_context(membership: Membership) -> OwnerContext:
    return OwnerContext(
        organization_id=membership.organization_id,
        owner_user_id=None,
        path_prefix=f"/{membership.organization.slug}",
        permissions=frozenset(permissions_for(membership.role)),
        allow_self_approval=membership.organization.allow_self_approval,
    )


def personal_context(admin: AdminUser) -> OwnerContext:
    if admin.profile_slug is None:
        raise api_error(409, "profile_slug_required", "Choose your username first.")
    return OwnerContext(
        organization_id=None,
        owner_user_id=admin.id,
        path_prefix=f"/@{admin.profile_slug}",
        permissions=frozenset(PERSONAL_PERMISSIONS),
        # Personal locations never require approval, so this is moot.
        allow_self_approval=True,
    )


# `X-Owner-Context: personal` selects the signed-in person instead of an organization.
OwnerContextHeader = Annotated[
    Literal["personal"] | None, Header(alias="X-Owner-Context")
]


def selects_personal(owner_context: str | None, organization_id: uuid.UUID | None) -> bool:
    """Whether the request asked for the personal context. Asking for both is an error."""
    if owner_context != "personal":
        return False
    if organization_id is not None:
        raise api_error(400, "owner_context_conflict",
                        "Send X-Owner-Context or X-Organization-ID, not both.")
    return True


async def get_owner_context(
    admin: AdminUser = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db),
    owner_context: OwnerContextHeader = None,
    organization_id: Annotated[
        uuid.UUID | None, Header(alias="X-Organization-ID")
    ] = None,
) -> OwnerContext:
    """`X-Owner-Context: personal` selects the signed-in person. Otherwise it's
    the selected (or sole) membership, so personal is never chosen implicitly."""
    if selects_personal(owner_context, organization_id):
        return personal_context(admin)
    membership = await get_current_membership(admin, db, organization_id)
    return organization_context(membership)


def require_permission(permission: Permission):
    """Dependency that returns the caller's owner context if it allows
    `permission`, and raises 403 otherwise."""

    async def check(
        context: OwnerContext = Depends(get_owner_context),
    ) -> OwnerContext:
        if not context.can(permission):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Your role doesn't allow this",
            )
        return context

    return check


async def get_web_risk_client() -> AsyncIterator[WebRiskClient]:
    settings = get_settings()
    api_key = settings.web_risk_api_key.strip()

    if not api_key:
        raise HTTPException(
            status_code=503,
            detail="URL safety checking is unavailable",
        )

    async with httpx.AsyncClient() as http_client:
        yield WebRiskClient(http_client, api_key=api_key)
