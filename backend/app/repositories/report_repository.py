import uuid
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.audit_log import AuditLog
from app.models.permission_event import PermissionEvent
from app.models.security_event import SecurityEvent
from app.models.testing_session import TestingSession
from app.services.audit_helper import ensure_utc


class ReportRepository:
    """Aggregation queries for session, permission, and security reports."""

    def get_session_stats(
        self,
        db: Session,
        *,
        user_id: uuid.UUID | None,
        date_from: datetime | None,
        date_to: datetime | None,
    ) -> tuple[int, dict[str, int], dict[str, int], float | None]:
        base = select(TestingSession).where(TestingSession.is_deleted.is_(False))
        if user_id is not None:
            base = base.where(TestingSession.user_id == user_id)
        if date_from is not None:
            base = base.where(TestingSession.created_at >= date_from)
        if date_to is not None:
            base = base.where(TestingSession.created_at <= date_to)

        sub = base.subquery()
        total = int(db.scalar(select(func.count()).select_from(sub)) or 0)

        status_rows = db.execute(
            select(sub.c.status, func.count()).group_by(sub.c.status)
        ).all()
        by_status = {str(row[0]): int(row[1]) for row in status_rows}

        scope_rows = db.execute(
            select(sub.c.test_scope, func.count()).group_by(sub.c.test_scope)
        ).all()
        by_scope = {str(row[0]): int(row[1]) for row in scope_rows}

        completed_times = db.execute(
            select(sub.c.started_at, sub.c.ended_at).where(
                sub.c.started_at.is_not(None),
                sub.c.ended_at.is_not(None),
            )
        ).all()
        avg_seconds: float | None = None
        if completed_times:
            durations = [
                max(
                    0.0,
                    (ensure_utc(row[1]) - ensure_utc(row[0])).total_seconds(),
                )
                for row in completed_times
            ]
            avg_seconds = round(sum(durations) / len(durations), 2)

        return total, by_status, by_scope, avg_seconds

    def get_permission_stats(
        self,
        db: Session,
        *,
        user_id: uuid.UUID | None,
        date_from: datetime | None,
        date_to: datetime | None,
    ) -> tuple[int, dict[str, int], dict[str, int]]:
        base = select(PermissionEvent)
        if user_id is not None:
            base = base.where(PermissionEvent.user_id == user_id)
        if date_from is not None:
            base = base.where(PermissionEvent.recorded_at >= date_from)
        if date_to is not None:
            base = base.where(PermissionEvent.recorded_at <= date_to)

        sub = base.subquery()
        total = int(db.scalar(select(func.count()).select_from(sub)) or 0)

        type_rows = db.execute(
            select(sub.c.permission_type, func.count()).group_by(sub.c.permission_type)
        ).all()
        by_type = {str(row[0]): int(row[1]) for row in type_rows}

        action_rows = db.execute(
            select(sub.c.action, func.count()).group_by(sub.c.action)
        ).all()
        by_event = {str(row[0]): int(row[1]) for row in action_rows}

        return total, by_type, by_event

    def get_security_and_audit_stats(
        self,
        db: Session,
        *,
        date_from: datetime | None,
        date_to: datetime | None,
    ) -> tuple[
        int,
        int,
        dict[str, int],
        dict[str, int],
        dict[str, int],
        int,
        dict[str, int],
    ]:
        sec_base = select(SecurityEvent)
        if date_from is not None:
            sec_base = sec_base.where(SecurityEvent.detected_at >= date_from)
        if date_to is not None:
            sec_base = sec_base.where(SecurityEvent.detected_at <= date_to)

        sec_sub = sec_base.subquery()
        total_sec = int(db.scalar(select(func.count()).select_from(sec_sub)) or 0)

        sev_rows = db.execute(
            select(sec_sub.c.severity, func.count()).group_by(sec_sub.c.severity)
        ).all()
        by_severity = {str(row[0]): int(row[1]) for row in sev_rows}

        status_rows = db.execute(
            select(sec_sub.c.status, func.count()).group_by(sec_sub.c.status)
        ).all()
        by_status = {str(row[0]): int(row[1]) for row in status_rows}
        open_sec = by_status.get("open", 0)

        cat_rows = db.execute(
            select(sec_sub.c.category, func.count()).group_by(sec_sub.c.category)
        ).all()
        by_category = {str(row[0]): int(row[1]) for row in cat_rows}

        audit_base = select(AuditLog)
        if date_from is not None:
            audit_base = audit_base.where(AuditLog.created_at >= date_from)
        if date_to is not None:
            audit_base = audit_base.where(AuditLog.created_at <= date_to)

        audit_sub = audit_base.subquery()
        total_audit = int(db.scalar(select(func.count()).select_from(audit_sub)) or 0)

        outcome_rows = db.execute(
            select(audit_sub.c.outcome, func.count()).group_by(audit_sub.c.outcome)
        ).all()
        audit_by_outcome = {str(row[0]): int(row[1]) for row in outcome_rows}

        return (
            total_sec,
            open_sec,
            by_severity,
            by_status,
            by_category,
            total_audit,
            audit_by_outcome,
        )

