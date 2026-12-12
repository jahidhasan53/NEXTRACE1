import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

AuditOutcome = Literal["success", "failure", "denied"]
SecuritySeverity = Literal["low", "medium", "high", "critical"]
SecurityEventStatus = Literal["open", "investigating", "resolved", "dismissed"]


class AuditLogResponse(BaseModel):
    """Immutable audit log response payload (excludes sensitive secrets)."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    actor_user_id: uuid.UUID | None
    actor_username_snapshot: str | None
    event_type: str
    resource_type: str
    resource_id: str | None
    action: str
    outcome: str
    ip_address: str | None
    request_id: str | None
    details: dict[str, Any] | None
    created_at: datetime


class SecurityEventResponse(BaseModel):
    """Security monitoring event payload for admin inspection and triage."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    user_id: uuid.UUID | None
    session_id: uuid.UUID | None
    category: str
    severity: str
    status: str
    title: str
    description: str
    source_ip: str | None
    details: dict[str, Any] | None
    detected_at: datetime
    resolved_at: datetime | None
    resolved_by: uuid.UUID | None
    created_at: datetime
    updated_at: datetime


class SecurityEventUpdateRequest(BaseModel):
    """Admin status transition payload for security event triage."""

    model_config = ConfigDict(extra="forbid")

    status: SecurityEventStatus
    resolution_note: str | None = Field(default=None, max_length=500)

    @field_validator("resolution_note")
    @classmethod
    def normalize_note(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned if cleaned else None

