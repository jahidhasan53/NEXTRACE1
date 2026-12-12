import uuid
from datetime import datetime
from typing import Literal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.audit_log import AuditLog
from app.models.security_event import SecurityEvent


def _escape_like(term: str) -> str:
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


class AuditRepository:
    """Read-only queries for AuditLog and triage queries for SecurityEvent."""

    def get_audit_log_by_id(self, db: Session, log_id: uuid.UUID) -> AuditLog | None:
        return db.scalar(select(AuditLog).where(AuditLog.id == log_id))

    def list_audit_logs(
        self,
        db: Session,
        *,
        actor_user_id: uuid.UUID | None = None,
        event_type: str | None = None,
        resource_type: str | None = None,
        outcome: str | None = None,
        request_id: str | None = None,
        search: str | None = None,
        date_from: datetime | None = None,
        date_to: datetime | None = None,
        sort_order: Literal["asc", "desc"] = "desc",
        page: int = 1,
        page_size: int = 20,
    ) -> tuple[list[AuditLog], int]:
        base_stmt = select(AuditLog)

        if actor_user_id is not None:
            base_stmt = base_stmt.where(AuditLog.actor_user_id == actor_user_id)
        if event_type:
            base_stmt = base_stmt.where(AuditLog.event_type == event_type.strip())
        if resource_type:
            base_stmt = base_stmt.where(AuditLog.resource_type == resource_type.strip())
        if outcome:
            base_stmt = base_stmt.where(AuditLog.outcome == outcome)
        if request_id:
            base_stmt = base_stmt.where(AuditLog.request_id == request_id.strip())
        if search:
            cleaned = search.strip().lower()
            if cleaned:
                pattern = f"%{_escape_like(cleaned)}%"
                base_stmt = base_stmt.where(
                    func.lower(AuditLog.event_type).like(pattern, escape="\\")
                    | func.lower(func.coalesce(AuditLog.actor_username_snapshot, "")).like(
                        pattern, escape="\\"
                    )
                    | func.lower(func.coalesce(AuditLog.resource_id, "")).like(
                        pattern, escape="\\"
                    )
                )
        if date_from is not None:
            base_stmt = base_stmt.where(AuditLog.created_at >= date_from)
        if date_to is not None:
            base_stmt = base_stmt.where(AuditLog.created_at <= date_to)

        total = int(
            db.scalar(select(func.count()).select_from(base_stmt.subquery())) or 0
        )

        order_col = (
            AuditLog.created_at.asc() if sort_order == "asc" else AuditLog.created_at.desc()
        )
        items_stmt = (
            base_stmt.order_by(order_col, AuditLog.id.asc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        items = list(db.scalars(items_stmt).all())
        return items, total

    def get_security_event_by_id(
        self, db: Session, event_id: uuid.UUID
    ) -> SecurityEvent | None:
        return db.scalar(select(SecurityEvent).where(SecurityEvent.id == event_id))

    def list_security_events(
        self,
        db: Session,
        *,
        category: str | None = None,
        severity: str | None = None,
        status: str | None = None,
        user_id: uuid.UUID | None = None,
        date_from: datetime | None = None,
        date_to: datetime | None = None,
        sort_order: Literal["asc", "desc"] = "desc",
        page: int = 1,
        page_size: int = 20,
    ) -> tuple[list[SecurityEvent], int]:
        base_stmt = select(SecurityEvent)

        if category:
            base_stmt = base_stmt.where(SecurityEvent.category == category.strip())
        if severity:
            base_stmt = base_stmt.where(SecurityEvent.severity == severity)
        if status:
            base_stmt = base_stmt.where(SecurityEvent.status == status)
        if user_id is not None:
            base_stmt = base_stmt.where(SecurityEvent.user_id == user_id)
        if date_from is not None:
            base_stmt = base_stmt.where(SecurityEvent.detected_at >= date_from)
        if date_to is not None:
            base_stmt = base_stmt.where(SecurityEvent.detected_at <= date_to)

        total = int(
            db.scalar(select(func.count()).select_from(base_stmt.subquery())) or 0
        )

        order_col = (
            SecurityEvent.detected_at.asc()
            if sort_order == "asc"
            else SecurityEvent.detected_at.desc()
        )
        items_stmt = (
            base_stmt.order_by(order_col, SecurityEvent.id.asc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        items = list(db.scalars(items_stmt).all())
        return items, total

