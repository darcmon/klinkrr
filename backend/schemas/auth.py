import uuid
from typing import Literal

from pydantic import BaseModel, Field


class LoginRequest(BaseModel):
    email: str
    password: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"


class OrganizationSummary(BaseModel):
    id: uuid.UUID
    name: str
    slug: str
    allow_self_approval: bool

    model_config = {"from_attributes": True}


class MembershipSummary(BaseModel):
    organization: OrganizationSummary
    role: str

    model_config = {"from_attributes": True}


class AdminUserResponse(BaseModel):
    """The signed-in user, their organization and what their role allows.

    The frontend decides what to show from `permissions`, never from `role`.
    `organization` and `role` are null when no organization is selected.
    """

    id: uuid.UUID
    email: str
    display_name: str
    avatar_url: str | None = None
    # Null until the user claims their permanent /@{profile_slug} address.
    profile_slug: str | None = None
    organization: OrganizationSummary | None
    role: str | None
    permissions: list[str]
    memberships: list[MembershipSummary] = Field(default_factory=list)
    sign_in_methods: list[Literal["password", "microsoft", "google"]]


class ProfileUpdate(BaseModel):
    display_name: str = Field(..., min_length=1, max_length=255)


class ProfileSlugClaim(BaseModel):
    profile_slug: str


class PasswordChange(BaseModel):
    current_password: str
    new_password: str = Field(..., min_length=12, max_length=128)
