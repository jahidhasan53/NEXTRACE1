import re
import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

_USERNAME_RE = re.compile(r"^[A-Za-z0-9_.-]{3,50}$")


class StrictAuthSchema(BaseModel):
    """Base schema forbidding unknown fields to prevent mass assignment."""

    model_config = ConfigDict(extra="forbid")


class RegisterRequest(StrictAuthSchema):
    """Public account registration payload (role assignment is never accepted)."""

    username: str = Field(..., min_length=3, max_length=50)
    email: EmailStr
    password: str = Field(..., min_length=12, max_length=128)
    full_name: str | None = Field(default=None, max_length=120)

    @field_validator("username")
    @classmethod
    def validate_username(cls, value: str) -> str:
        cleaned = value.strip()
        if not _USERNAME_RE.match(cleaned):
            raise ValueError(
                "Username must be 3-50 characters and contain only letters, digits, '_', '.', or '-'."
            )
        return cleaned

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: EmailStr) -> str:
        return str(value).strip().lower()


class LoginRequest(StrictAuthSchema):
    """User login credentials payload."""

    identifier: str = Field(
        ...,
        min_length=3,
        max_length=255,
        description="Username or email address",
    )
    password: str = Field(..., min_length=1, max_length=128)


class RefreshRequest(StrictAuthSchema):
    """Optional JSON body refresh token for non-browser API clients."""

    refresh_token: str | None = Field(default=None, min_length=10, max_length=2048)


class LogoutRequest(StrictAuthSchema):
    """Logout options supporting single-session or all-session revocation."""

    refresh_token: str | None = Field(default=None, min_length=10, max_length=2048)
    all_sessions: bool = False


class ChangePasswordRequest(StrictAuthSchema):
    """Authenticated password update payload."""

    current_password: str = Field(..., min_length=1, max_length=128)
    new_password: str = Field(..., min_length=12, max_length=128)


class ForgotPasswordRequest(StrictAuthSchema):
    """Password reset request payload."""

    email: EmailStr

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: EmailStr) -> str:
        return str(value).strip().lower()


class ResetPasswordRequest(StrictAuthSchema):
    """Password reset completion payload using single-use reset token."""

    token: str = Field(..., min_length=16, max_length=512)
    new_password: str = Field(..., min_length=12, max_length=128)


class AuthUserResponse(BaseModel):
    """Safe authenticated user representation (excludes password hashes and secrets)."""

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
    created_at: datetime


class TokenResponse(BaseModel):
    """Access token response; browser refresh tokens are issued via HttpOnly cookie."""

    access_token: str
    token_type: str = "bearer"
    expires_in: int
    refresh_token: str | None = Field(
        default=None,
        description="Returned only when explicitly requested by non-cookie API clients; never store in browser localStorage.",
    )
    user: AuthUserResponse


class AuthMessageResponse(BaseModel):
    """Standard status message returned by auth lifecycle endpoints."""

    message: str

