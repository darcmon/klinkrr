from datetime import datetime, timezone

from backend.services.profile_picture import get_profile_picture

from authlib.integrations.starlette_client import OAuth
from authlib.common.errors import AuthlibBaseError
from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.config import get_settings
from backend.db.session import get_db
from backend.dependencies import create_user_token
from backend.models.admin_user import AdminUser
from backend.rate_limit import RateLimiter
from backend.services.audit_service import audit_service
import logging

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/admin/auth", tags=["oauth"])
settings = get_settings()

oauth = OAuth()

oauth.register(
    name="microsoft",
    client_id=settings.microsoft_client_id,
    client_secret=settings.microsoft_client_secret,
    server_metadata_url="https://login.microsoftonline.com/common/v2.0/.well-known/openid-configuration",
    client_kwargs={
        "scope": "openid email profile User.Read",
        "token_endpoint_auth_method": "client_secret_post",
    },
)

oauth.register(
    name="google",
    client_id=settings.google_client_id,
    client_secret=settings.google_client_secret,
    server_metadata_url="https://accounts.google.com/.well-known/openid-configuration",
    client_kwargs={"scope": "openid email profile"},
)

# The sub column for each provider
SUB_FIELD = {"microsoft": "microsoft_sub", "google": "google_sub"}

# One sign-in is two requests (start + callback). 20 a minute per IP leaves
# room for an office signing in together behind one address.
sign_in_limiter = RateLimiter(limit=20, window=60)


def _rate_limited(request: Request) -> RedirectResponse | None:
    """Send this IP back to the login page if it has made too many sign-in requests."""
    ip = request.client.host if request.client else "unknown"
    if sign_in_limiter.allow(ip):
        return None
    # Logged, not audited: auditing each refusal would let a flood fill the audit table.
    logger.warning("Sign-in rate limit reached for %s", ip)
    return RedirectResponse(f"{settings.frontend_url}/login?error=rate_limited")

# Microsoft's fixed consumer tenant (personal accounts never emit `xms_edov`),
# paired with Microsoft-owned mailbox domains so third-party aliases on MSA
# accounts cannot auto-link by email.
MICROSOFT_MSA_TENANT_ID = "9188040d-6c67-4c5b-b112-36a304b66dad"
MICROSOFT_CONSUMER_DOMAINS = frozenset({"outlook.com", "hotmail.com", "live.com", "msn.com"})


class LinkRequired(Exception):
    """The email belongs to an account this sign-in isn't allowed to attach to."""


class UnverifiedEmail(Exception):
    """Sign-up is open, but the provider doesn't vouch for this email address."""


def provider_verified_email(provider: str, info: dict) -> bool:
    """Whether the provider vouches that this person owns `info["email"]`.

    Microsoft lets organizations put any address on their users, so its email
    claim alone proves nothing. Work/school accounts must carry `xms_edov`
    (an optional claim enabled in the app registration's token configuration).
    Personal Microsoft accounts (MSA tenant) never emit `xms_edov`, so we
    accept them only when the mailbox domain is Microsoft-controlled.
    """
    if provider == "google":
        return info.get("email_verified") is True
    if info.get("xms_edov") in (True, "1", "true"):
        return True
    domain = (info.get("email") or "").strip().lower().rpartition("@")[2]
    return (
        info.get("tid") == MICROSOFT_MSA_TENANT_ID
        and domain in MICROSOFT_CONSUMER_DOMAINS
    )


async def _find_or_onboard(
    provider: str, sub: str, email: str, email_verified: bool, db: AsyncSession,
    name: str | None = None,
) -> AdminUser | None:
    """
    Shared identity resolution, per-provider onboarding policy.

    1. Match by provider sub (returning user) — authoritative
    2. Match by email — only with a provider-verified email, and only into an
       account that has never signed in with any provider (the bootstrap owner,
       people added by email). Anything else raises LinkRequired rather than
       attaching. ponytail: a second provider on a used account isn't
       supported; add Settings linking if people need it.
    3. Unknown user: create the account when this provider's self-serve switch
       is on and the email is provider-verified. Otherwise refuse.
    """
    sub_field = SUB_FIELD[provider]

    # 1. Returning SSO user
    result = await db.execute(
        select(AdminUser).where(
            getattr(AdminUser, sub_field) == sub,
            AdminUser.is_active.is_(True),
        )
    )
    user = result.scalar_one_or_none()
    if user:
        return user

    # 2. Known email — attach only when ownership of the address is proven
    result = await db.execute(
        select(AdminUser).where(
            AdminUser.email == email,
            AdminUser.is_active.is_(True),
        )
    )
    user = result.scalar_one_or_none()
    if user:
        never_used = user.microsoft_sub is None and user.google_sub is None
        if not (email_verified and never_used):
            raise LinkRequired

        setattr(user, sub_field, sub)
        await db.flush()
        await audit_service.log(
            db,
            action="sign_in_method_linked",
            entity_type="admin_user",
            entity_id=user.id,
            actor=user.email,
            actor_id=user.id,
            details={"provider": provider},
        )
        return user

    # 3. Unknown user: sign-up, if this provider's switch is on
    self_serve = {
        "google": settings.google_self_serve_enabled,
        "microsoft": settings.microsoft_self_serve_enabled,
    }
    if not self_serve[provider]:
        return None
    if not email_verified:
        raise UnverifiedEmail

    # A deactivated account with this sub or email stays refused; never make a second one.
    existing = await db.execute(
        select(AdminUser.id).where(
            or_(getattr(AdminUser, sub_field) == sub, AdminUser.email == email)
        )
    )
    if existing.first() is not None:
        return None

    # ponytail: two first sign-ins at the same moment hit the unique constraint
    # and one gets a 500; catch IntegrityError and retry the lookup if seen.
    user = AdminUser(
        email=email,
        display_name=name or email.split("@", 1)[0],
        is_active=True,
        **{sub_field: sub},
    )
    db.add(user)
    await db.flush()
    await audit_service.log(
        db, action="account_created", entity_type="admin_user",
        entity_id=user.id, actor=user.email, actor_id=user.id,
        details={"provider": provider},
    )
    return user


# Why a sign-in was refused → the `?error=` the login page explains.
LOGIN_ERRORS = {
    "missing_claims": "provider",
    "provider_error": "provider",
    "link_required": "link_required",
    "unverified_email": "unverified_email",
    "unauthorized": "unauthorized",
}


async def _sign_in_failed(
    db, request, provider, reason, email=None, code=None
) -> RedirectResponse:
    """Audit a refused sign-in and send the person back to the login page."""
    # The attempted email is unverified, so it goes in details, not `actor`.
    details = {"provider": provider, "reason": reason, "email": email}
    if code:
        details["code"] = code  # the provider's error, e.g. access_denied
    await audit_service.log(
        db,
        action="sign_in_failed",
        entity_type="admin_user",
        entity_id=None,
        request=request,
        details=details,
    )
    return RedirectResponse(f"{settings.frontend_url}/login?error={LOGIN_ERRORS[reason]}")


async def _handle_callback(provider: str, request: Request, db: AsyncSession):
    limited = _rate_limited(request)
    if limited:
        return limited

    client = oauth.create_client(provider)
    try:
        token = await client.authorize_access_token(
            request,
            claims_options={"iss": {"essential": False}},
        )
    except AuthlibBaseError as error:
        # Cancelled at the provider, mismatched state, or a rejected token.
        return await _sign_in_failed(
            db, request, provider, "provider_error", code=error.error
        )
    info = token.get("userinfo")
    # Don't log `info`: it holds the user's name, email and provider ids.

    if not info or not info.get("email") or not info.get("sub"):
        email = (info or {}).get("email")
        return await _sign_in_failed(db, request, provider, "missing_claims", email)

    try:
        user = await _find_or_onboard(
            provider=provider,
            sub=info["sub"],
            email=info["email"].lower(),
            email_verified=provider_verified_email(provider, info),
            db=db,
            name=info.get("name"),
        )
    except LinkRequired:
        return await _sign_in_failed(
            db, request, provider, "link_required", info["email"].lower()
        )
    except UnverifiedEmail:
        return await _sign_in_failed(
            db, request, provider, "unverified_email", info["email"].lower()
        )

    if not user:
        return await _sign_in_failed(
            db, request, provider, "unauthorized", info["email"].lower()
        )

    user.avatar_url = await get_profile_picture(provider, info, token)
    user.last_login_at = datetime.now(timezone.utc)
    await db.flush()
    await audit_service.log(
        db,
        action="sign_in",
        entity_type="admin_user",
        entity_id=user.id,
        actor=user.email,
        actor_id=user.id,
        request=request,
        details={"provider": provider},
    )

    jwt_token = create_user_token(user)
    return RedirectResponse(f"{settings.frontend_url}/auth/callback?token={jwt_token}")


@router.get("/microsoft")
async def microsoft_login(request: Request):
    limited = _rate_limited(request)
    if limited:
        return limited
    redirect_uri = str(request.url_for("microsoft_callback"))
    return await oauth.microsoft.authorize_redirect(request, redirect_uri)


@router.get("/microsoft/callback", name="microsoft_callback")
async def microsoft_callback(request: Request, db: AsyncSession = Depends(get_db)):
    return await _handle_callback("microsoft", request, db)


@router.get("/google")
async def google_login(request: Request):
    limited = _rate_limited(request)
    if limited:
        return limited
    redirect_uri = str(request.url_for("google_callback"))
    return await oauth.google.authorize_redirect(request, redirect_uri)


@router.get("/google/callback", name="google_callback")
async def google_callback(request: Request, db: AsyncSession = Depends(get_db)):
    return await _handle_callback("google", request, db)
