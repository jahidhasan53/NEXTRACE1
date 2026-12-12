import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy.orm import Session

from app.models.audit_log import AuditLog
from app.models.security_event import SecurityEvent
from app.models.user import User

_SENSITIVE_DETAIL_KEYS = frozenset(
    {
        "password",
        "passwd",
        "password_hash",
        "current_password",
        "new_password",
        "secret",
        "secret_key",
        "token",
        "access_token",
        "refresh_token",
        "reset_token",
        "authorization",
        "cookie",
        "api_key",
    }
)


def _sanitize_details(details: dict[str, Any] | None) -> dict[str, Any] | None:
    if details is None:
        return None
    sanitized: dict[str, Any] = {}
    for key, val in details.items():
        if any(sensitive in str(key).lower() for sensitive in _SENSITIVE_DETAIL_KEYS):
            sanitized[str(key)] = "[REDACTED]"
        elif isinstance(val, dict):
            sanitized[str(key)] = _sanitize_details(val)
        else:
            sanitized[str(key)] = val
    return sanitized


def ensure_utc(dt: datetime) -> datetime:
    """Normalize naive or offset datetimes to timezone-aware UTC."""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def record_audit_event(
    db: Session,
    *,
    event_type: str,
    resource_type: str,
    action: str,
    outcome: str,
    actor: User | None = None,
    resource_id: str | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
    request_id: str | None = None,
    details: dict[str, Any] | None = None,
) -> None:
    """Append an immutable AuditLog entry without storing secrets or passwords."""
    db.add(
        AuditLog(
            actor_user_id=actor.id if actor else None,
            actor_username_snapshot=actor.username if actor else None,
            event_type=event_type,
            resource_type=resource_type,
            resource_id=resource_id,
            action=action,
            outcome=outcome,
            ip_address=ip_address,
            user_agent=user_agent[:255] if user_agent else None,
            request_id=request_id,
            details=_sanitize_details(details),
        )
    )


def record_security_event(
    db: Session,
    *,
    category: str,
    severity: str,
    title: str,
    description: str,
    user_id: uuid.UUID | None = None,
    session_id: uuid.UUID | None = None,
    source_ip: str | None = None,
    details: dict[str, Any] | None = None,
) -> None:
    """Persist a security monitoring event for administrative triage."""
    db.add(
        SecurityEvent(
            user_id=user_id,
            session_id=session_id,
            category=category,
            severity=severity,
            status="open",
            title=title,
            description=description,
            source_ip=source_ip,
            details=_sanitize_details(details),
        )
    )
