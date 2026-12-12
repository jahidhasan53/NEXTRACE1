import uuid
from datetime import datetime

from pydantic import BaseModel, Field


class SessionStatsSummary(BaseModel):
    """Aggregated testing session statistics."""

    total_sessions: int = Field(..., ge=0)
    by_status: dict[str, int]
    by_scope: dict[str, int]
    average_duration_seconds: float | None = None


class PermissionStatsSummary(BaseModel):
    """Aggregated consent-based permission testing statistics."""

    total_events: int = Field(..., ge=0)
    by_permission_type: dict[str, int]
    by_event_type: dict[str, int]


class SecurityStatsSummary(BaseModel):
    """Aggregated security event and audit summary (Admin-scoped)."""

    total_security_events: int = Field(..., ge=0)
    open_security_events: int = Field(..., ge=0)
    by_severity: dict[str, int]
    by_status: dict[str, int]
    by_category: dict[str, int]
    total_audit_events: int = Field(..., ge=0)
    audit_by_outcome: dict[str, int]


class PlatformSummaryReportResponse(BaseModel):
    """Combined summary report scoped to user or admin view."""

    scope: str
    scoped_user_id: uuid.UUID | None
    date_from: datetime | None
    date_to: datetime | None
    sessions: SessionStatsSummary
    permissions: PermissionStatsSummary
    security: SecurityStatsSummary | None = None


class SessionReportResponse(BaseModel):
    """Detailed testing session report."""

    scope: str
    scoped_user_id: uuid.UUID | None
    date_from: datetime | None
    date_to: datetime | None
    summary: SessionStatsSummary
    permissions: PermissionStatsSummary


class SecurityReportResponse(BaseModel):
    """Admin-only security and audit compliance report."""

    date_from: datetime | None
    date_to: datetime | None
    security: SecurityStatsSummary

