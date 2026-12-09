from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from backend.db.session import get_db
from backend.dependencies import (
    OwnerContextHeader,
    get_current_admin,
    load_memberships,
    select_membership,
    selects_personal,
)
from backend.errors import api_error
from backend.models.admin_user import AdminUser
from backend.permissions import PERSONAL_PERMISSIONS, permissions_for
from backend.schemas.auth import (
    AdminUserResponse,
    MembershipSummary,
    OrganizationSummary,
    ProfileUpdate,
    ProfileSlugClaim,
)
from backend.services.audit_service import audit_service
from backend.services.slugs import (
    RESERVED_SLUGS,
    SlugStatus,
    Unavailable,
    is_valid_slug,
    slug_error_message,
)

router = APIRouter(prefix="/admin", tags=["auth"])


async def _me_response(
    db: AsyncSession, admin: AdminUser, organization_id: UUID | None = None,
    owner_context: str | None = None,
) -> AdminUserResponse:
    memberships = await load_memberships(db, admin.id)
    personal = selects_personal(owner_context, organization_id)
    membership = None if personal else select_membership(memberships, organization_id)
    if personal:
        permissions = PERSONAL_PERMISSIONS
    elif membership:
        permissions = permissions_for(membership.role)
    else:
        permissions = []
    sign_in_methods = [
        method
        for method, linked in (
            ("microsoft", admin.microsoft_sub),
            ("google", admin.google_sub),
        )
        if linked
    ]
    return AdminUserResponse(
        id=admin.id,
        email=admin.email,
        display_name=admin.display_name,
        avatar_url=admin.avatar_url,
        profile_slug=admin.profile_slug,
        organization=(
            OrganizationSummary.model_validate(membership.organization)
            if membership
            else None
        ),
        role=membership.role if membership else None,
        permissions=permissions,
        memberships=[MembershipSummary.model_validate(item) for item in memberships],
        sign_in_methods=sign_in_methods,
    )


@router.get("/me", response_model=AdminUserResponse)
async def get_me(
    admin: AdminUser = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db),
    organization_id: UUID | None = Header(default=None, alias="X-Organization-ID"),
    owner_context: OwnerContextHeader = None,
):
    return await _me_response(db, admin, organization_id, owner_context)


@router.patch("/me", response_model=AdminUserResponse)
async def update_me(
    body: ProfileUpdate,
    db: AsyncSession = Depends(get_db),
    admin: AdminUser = Depends(get_current_admin),
    organization_id: UUID | None = Header(default=None, alias="X-Organization-ID"),
    owner_context: OwnerContextHeader = None,
):
    display_name = body.display_name.strip()
    if not display_name:
        raise HTTPException(status_code=422, detail="Display name can't be blank")

    admin.display_name = display_name
    await db.flush()
    return await _me_response(db, admin, organization_id, owner_context)


def _profile_slug_error(reason: Unavailable) -> HTTPException:
    # Same codes and messages as location slugs, so the UI handles both alike.
    return api_error(
        409, f"slug_{reason}", slug_error_message(SlugStatus(reason), None)
    )


@router.post("/me/profile-slug", response_model=AdminUserResponse)
async def claim_profile_slug(
    body: ProfileSlugClaim,
    request: Request,
    db: AsyncSession = Depends(get_db),
    admin: AdminUser = Depends(get_current_admin),
    organization_id: UUID | None = Header(default=None, alias="X-Organization-ID"),
    owner_context: OwnerContextHeader = None,
):
    """Claim the permanent /@{profile_slug} address. It is set once and never
    changes; repeating the same claim succeeds, so a retry is harmless."""
    slug = body.profile_slug
    if not is_valid_slug(slug):
        raise _profile_slug_error("invalid")
    if slug in RESERVED_SLUGS:
        raise _profile_slug_error("reserved")

    # Lock this user's row so two concurrent claims can't both see "unset".
    await db.execute(
        select(AdminUser)
        .where(AdminUser.id == admin.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if admin.profile_slug == slug:
        return await _me_response(db, admin, organization_id, owner_context)
    if admin.profile_slug is not None:
        raise api_error(
            409, "profile_slug_permanent", "Your profile address can't be changed."
        )

    try:
        async with db.begin_nested():
            admin.profile_slug = slug
            await db.flush()
    except IntegrityError:
        # Someone else holds it. Don't say who: profile owners aren't public yet.
        raise _profile_slug_error("taken")

    await audit_service.log(
        db,
        action="profile_slug_claimed",
        entity_type="admin_user",
        entity_id=admin.id,
        actor=admin.email,
        actor_id=admin.id,
        request=request,
        details={"profile_slug": slug},
    )
    return await _me_response(db, admin, organization_id, owner_context)
