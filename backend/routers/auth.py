from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from backend.db.session import get_db
from backend.dependencies import (
    create_user_token,
    get_current_admin,
    hash_password,
    load_memberships,
    select_membership,
    verify_password,
)
from backend.errors import api_error
from backend.models.admin_user import AdminUser
from backend.permissions import permissions_for
from backend.schemas.auth import (
    AdminUserResponse,
    LoginRequest,
    MembershipSummary,
    OrganizationSummary,
    PasswordChange,
    ProfileUpdate,
    ProfileSlugClaim,
    TokenResponse,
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


@router.post("/login", response_model=TokenResponse)
async def login(body: LoginRequest, db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(AdminUser).where(
            func.lower(AdminUser.email) == body.email.strip().lower(),
            AdminUser.is_active.is_(True),
        )
    )
    user = result.scalar_one_or_none()

    if not user or not verify_password(body.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
        )

    user.last_login_at = datetime.now(timezone.utc)
    await db.flush()

    token = create_user_token(user)
    return TokenResponse(access_token=token)


async def _me_response(
    db: AsyncSession, admin: AdminUser, organization_id: UUID | None = None,
) -> AdminUserResponse:
    memberships = await load_memberships(db, admin.id)
    membership = select_membership(memberships, organization_id)
    sign_in_methods = [
        method
        for method, linked in (
            ("password", admin.password_hash),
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
        permissions=permissions_for(membership.role) if membership else [],
        memberships=[MembershipSummary.model_validate(item) for item in memberships],
        sign_in_methods=sign_in_methods,
    )


@router.get("/me", response_model=AdminUserResponse)
async def get_me(
    admin: AdminUser = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db),
    organization_id: UUID | None = Header(default=None, alias="X-Organization-ID"),
):
    return await _me_response(db, admin, organization_id)


@router.patch("/me", response_model=AdminUserResponse)
async def update_me(
    body: ProfileUpdate,
    db: AsyncSession = Depends(get_db),
    admin: AdminUser = Depends(get_current_admin),
    organization_id: UUID | None = Header(default=None, alias="X-Organization-ID"),
):
    display_name = body.display_name.strip()
    if not display_name:
        raise HTTPException(status_code=422, detail="Display name can't be blank")

    admin.display_name = display_name
    await db.flush()
    return await _me_response(db, admin, organization_id)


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
        return await _me_response(db, admin, organization_id)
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
    return await _me_response(db, admin, organization_id)


@router.post("/me/password", status_code=204)
async def change_password(
    body: PasswordChange,
    request: Request,
    db: AsyncSession = Depends(get_db),
    admin: AdminUser = Depends(get_current_admin),
):
    # 400 rather than 401 for a wrong current password: the client treats
    # 401 as "signed out".
    if not admin.password_hash:
        raise HTTPException(
            status_code=400,
            detail="Your account signs in with Microsoft or Google and has no password",
        )
    if not verify_password(body.current_password, admin.password_hash):
        raise HTTPException(status_code=400, detail="Current password is incorrect")

    admin.password_hash = hash_password(body.new_password)
    await db.flush()

    await audit_service.log(
        db,
        action="password_changed",
        entity_type="admin_user",
        entity_id=admin.id,
        actor=admin.email,
        actor_id=admin.id,
        request=request,
    )
    return Response(status_code=204)
