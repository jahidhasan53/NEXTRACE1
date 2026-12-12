import re
import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from app.core.permissions import RoleName

_USERNAME_RE = re.compile(r"^[A-Za-z0-9_.-]{3,50}$")

AccountStatusType = Literal["active", "inactive", "suspended", "pending_verification"]


class StrictUserSchema(BaseModel):
    """Base schema forbidding unknown attributes to prevent mass assignment."""

    model_config = ConfigDict(extra="forbid")


class UserProfileUpdateRequest(StrictUserSchema):
    """Permitted self-service profile updates (never accepts role/status/security fields)."""

    full_name: str | None = Field(default=None, max_length=120)
    username: str | None = Field(default=None, min_length=3, max_length=50)

    @field_validator("username")
    @classmethod
    def validate_username(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if not _USERNAME_RE.match(cleaned):
            raise ValueError(
                "Username must be 3-50 characters and contain only letters, digits, '_', '.', or '-'."
            )
        return cleaned

    @field_validator("full_name")
    @classmethod
    def normalize_full_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        return stripped if stripped else None


class ChangeEmailRequest(StrictUserSchema):
    """Verified email change request requiring current password confirmation."""

    new_email: EmailStr
    current_password: str = Field(..., min_length=1, max_length=128)

    @field_validator("new_email")
    @classmethod
    def normalize_email(cls, value: EmailStr) -> str:
        return str(value).strip().lower()


class ConfirmEmailChangeRequest(StrictUserSchema):
    """Single-use email verification confirmation token payload."""

    token: str = Field(..., min_length=16, max_length=512)


class AdminUserUpdateRequest(StrictUserSchema):
    """Administrative user management update payload."""

    full_name: str | None = Field(default=None, max_length=120)
    status: AccountStatusType | None = None
    is_verified: bool | None = None

    @field_validator("full_name")
    @classmethod
    def normalize_full_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        return stripped if stripped else None


class RoleAssignRequest(StrictUserSchema):
    """Administrative role assignment payload."""

    role_name: RoleName


class RoleResponse(BaseModel):
    """Public RBAC role metadata."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    description: str | None
    is_system: bool


class UserDetailResponse(BaseModel):
    """Safe user profile/admin representation excluding hashes and internal tokens."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    username: str
    email: EmailStr
    full_name: str | None
    status: str
    is_active: bool
    is_verified: bool
    roles: list[str]
    last_login_at: datetime | None
    password_changed_at: datetime | None
    created_at: datetime
    updated_at: datetime

