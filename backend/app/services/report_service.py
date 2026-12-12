import uuid
from datetime import datetime

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.core.permissions import RoleName
from app.models.user import User
from app.repositories.report_repository import ReportRepository
from app.repositories.user_repository import UserRepository
from app.schemas.report import (
    PermissionStatsSummary,
    PlatformSummaryReportResponse,
    SecurityReportResponse,
    SecurityStatsSummary,
    SessionReportResponse,
    SessionStatsSummary,
)


class ReportService:
    """Service layer for authorized user-scoped and admin-scoped analytics reports."""

    def __init__(self, *, report_repo: ReportRepository | None = None) -> None:
        self.report_repo = report_repo or ReportRepository()

    @staticmethod
    def _is_admin(user: User) -> bool:
        return RoleName.ADMIN.value in set(UserRepository.extract_role_names(user))

    @staticmethod
    def _validate_date_range(
        date_from: datetime | None, date_to: datetime | None
    ) -> None:
        if date_from is not None and date_to is not None and date_from > date_to:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="'date_from' must be earlier than or equal to 'date_to'.",
            )

    def _resolve_scope(
        self,
        *,
        current_user: User,
        requested_user_id: uuid.UUID | None,
    ) -> tuple[str, uuid.UUID | None, bool]:
        is_admin = self._is_admin(current_user)
        if not is_admin:
            if (
                requested_user_id is not None
                and requested_user_id != current_user.id
            ):
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="You can only view reports for your own account.",
                )
            return "user", current_user.id, False

        return ("admin", requested_user_id, True)

    def get_summary_report(
        self,
        db: Session,
        *,
        current_user: User,
        requested_user_id: uuid.UUID | None,
        date_from: datetime | None,
        date_to: datetime | None,
    ) -> PlatformSummaryReportResponse:
        self._validate_date_range(date_from, date_to)
        scope, target_user_id, is_admin = self._resolve_scope(
            current_user=current_user, requested_user_id=requested_user_id
        )

        s_total, s_status, s_scope, avg_dur = self.report_repo.get_session_stats(
            db, user_id=target_user_id, date_from=date_from, date_to=date_to
        )
        p_total, p_type, p_event = self.report_repo.get_permission_stats(
            db, user_id=target_user_id, date_from=date_from, date_to=date_to
        )

        security_summary: SecurityStatsSummary | None = None
        if is_admin:
            (
                sec_total,
                open_sec,
                sev,
                sec_status,
                cat,
                aud_total,
                aud_out,
            ) = self.report_repo.get_security_and_audit_stats(
                db, date_from=date_from, date_to=date_to
            )
            security_summary = SecurityStatsSummary(
                total_security_events=sec_total,
                open_security_events=open_sec,
                by_severity=sev,
                by_status=sec_status,
                by_category=cat,
                total_audit_events=aud_total,
                audit_by_outcome=aud_out,
            )

        return PlatformSummaryReportResponse(
            scope=scope,
            scoped_user_id=target_user_id,
            date_from=date_from,
            date_to=date_to,
            sessions=SessionStatsSummary(
                total_sessions=s_total,
                by_status=s_status,
                by_scope=s_scope,
                average_duration_seconds=avg_dur,
            ),
            permissions=PermissionStatsSummary(
                total_events=p_total,
                by_permission_type=p_type,
                by_event_type=p_event,
            ),
            security=security_summary,
        )

    def get_sessions_report(
        self,
        db: Session,
        *,
        current_user: User,
        requested_user_id: uuid.UUID | None,
        date_from: datetime | None,
        date_to: datetime | None,
    ) -> SessionReportResponse:
        self._validate_date_range(date_from, date_to)
        scope, target_user_id, _ = self._resolve_scope(
            current_user=current_user, requested_user_id=requested_user_id
        )

        s_total, s_status, s_scope, avg_dur = self.report_repo.get_session_stats(
            db, user_id=target_user_id, date_from=date_from, date_to=date_to
        )
        p_total, p_type, p_event = self.report_repo.get_permission_stats(
            db, user_id=target_user_id, date_from=date_from, date_to=date_to
        )

        return SessionReportResponse(
            scope=scope,
            scoped_user_id=target_user_id,
            date_from=date_from,
            date_to=date_to,
            summary=SessionStatsSummary(
                total_sessions=s_total,
                by_status=s_status,
                by_scope=s_scope,
                average_duration_seconds=avg_dur,
            ),
            permissions=PermissionStatsSummary(
                total_events=p_total,
                by_permission_type=p_type,
                by_event_type=p_event,
            ),
        )

    def get_security_report(
        self,
        db: Session,
        *,
        date_from: datetime | None,
        date_to: datetime | None,
    ) -> SecurityReportResponse:
        self._validate_date_range(date_from, date_to)
        (
            sec_total,
            open_sec,
            sev,
            sec_status,
            cat,
            aud_total,
            aud_out,
        ) = self.report_repo.get_security_and_audit_stats(
            db, date_from=date_from, date_to=date_to
        )
        return SecurityReportResponse(
            date_from=date_from,
            date_to=date_to,
            security=SecurityStatsSummary(
                total_security_events=sec_total,
                open_security_events=open_sec,
                by_severity=sev,
                by_status=sec_status,
                by_category=cat,
                total_audit_events=aud_total,
                audit_by_outcome=aud_out,
            ),
        )

