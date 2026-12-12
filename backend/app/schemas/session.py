import uuid
from datetime import datetime
from typing import Literal

from pydantic import AliasChoices, BaseModel, ConfigDict, Field, field_validator

SessionStatus = Literal["CREATED", "ACTIVE", "COMPLETED", "CANCELLED", "EXPIRED"]
SessionType = Literal[
    "consent_check",
    "camera_permission",
    "location_permission",
    "combined",
]


class StrictSessionSchema(BaseModel):
    """Base schema forbidding unknown fields (blocks client-supplied user_id or mass assignment)."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)


class SessionCreateRequest(StrictSessionSchema):
    """Payload to create a consent-based testing session."""

    name: str = Field(
        ...,
        min_length=3,
        max_length=150,
        validation_alias=AliasChoices("name", "title"),
    )
    description: str | None = Field(default=None, max_length=2000)
    session_type: SessionType = Field(
        default="consent_check",
        validation_alias=AliasChoices("session_type", "test_scope"),
    )
    consent_confirmed: bool = True
    duration_minutes: int | None = Field(default=None, ge=1, le=10080)
    auto_start: bool = False

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 3:
            raise ValueError("Session name must be at least 3 non-whitespace characters.")
        return cleaned

    @field_validator("description")
    @classmethod
    def normalize_description(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned if cleaned else None

    @field_validator("consent_confirmed")
    @classmethod
    def require_consent(cls, value: bool) -> bool:
        if not value:
            raise ValueError("Explicit user consent confirmation is required to create a testing session.")
        return value


class SessionUpdateRequest(StrictSessionSchema):
    """Permitted updates on an active or created testing session."""

    name: str | None = Field(
        default=None,
        min_length=3,
        max_length=150,
        validation_alias=AliasChoices("name", "title"),
    )
    description: str | None = Field(default=None, max_length=2000)
    status: Literal["CANCELLED", "COMPLETED"] | None = None

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if len(cleaned) < 3:
            raise ValueError("Session name must be at least 3 non-whitespace characters.")
        return cleaned

    @field_validator("description")
    @classmethod
    def normalize_description(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned if cleaned else None


class SessionResponse(BaseModel):
    """Testing session representation without unnecessary sensitive data."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    description: str | None
    user_id: uuid.UUID
    session_type: str
    status: str
    consent_confirmed: bool
    duration_minutes: int
    created_at: datetime
    started_at: datetime | None
    ended_at: datetime | None
    expires_at: datetime | None
    updated_at: datetime


class SessionCleanupResponse(BaseModel):
    """Result of expired session cleanup operation."""

    expired_count: int = Field(..., ge=0)

