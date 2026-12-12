import math
import uuid
from datetime import datetime, timezone
from typing import Literal

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.core.permissions import RoleName
from app.models.user import User
from app.repositories.audit_repository import AuditRepository
from app.repositories.user_repository import UserRepository
from app.schemas.audit import (
    AuditLogResponse,
    SecurityEventResponse,
    SecurityEventUpdateRequest,
)
from app.schemas.common import PaginatedResponse
from app.services.audit_helper import record_audit_event


class AuditAndSecurityService:
    """Service layer for immutable AuditLog access and SecurityEvent triage."""

    def __init__(self, *, audit_repo: AuditRepository | None = None) -> None:
        self.audit_repo = audit_repo or AuditRepository()

    @staticmethod
    def _is_admin(user: User) -> bool:
        return RoleName.ADMIN.value in set(UserRepository.extract_role_names(user))

    def list_audit_logs(
        self,
        db: Session,
        *,
        current_user: User,
        filter_actor_user_id: uuid.UUID | None,
        event_type: str | None,
        resource_type: str | None,
        outcome: str | None,
        request_id: str | None,
        search: str | None,
        date_from: datetime | None,
        date_to: datetime | None,
        sort_order: Literal["asc", "desc"],
        page: int,
        page_size: int,
    ) -> PaginatedResponse[AuditLogResponse]:
        is_admin = self._is_admin(current_user)
        if not is_admin:
            if (
                filter_actor_user_id is not None
                and filter_actor_user_id != current_user.id
            ):
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="You can only view your own audit log records.",
                )
            scoped_actor_id: uuid.UUID | None = current_user.id
        else:
            scoped_actor_id = filter_actor_user_id

        items, total = self.audit_repo.list_audit_logs(
            db,
            actor_user_id=scoped_actor_id,
            event_type=event_type,
            resource_type=resource_type,
            outcome=outcome,
            request_id=request_id,
            search=search,
            date_from=date_from,
            date_to=date_to,
            sort_order=sort_order,
            page=page,
            page_size=page_size,
        )
        total_pages = math.ceil(total / page_size) if total > 0 else 0
        return PaginatedResponse(
            items=[AuditLogResponse.model_validate(item) for item in items],
            total=total,
            page=page,
            page_size=page_size,
            total_pages=total_pages,
        )

    def get_audit_log(
        self,
        db: Session,
        *,
        log_id: uuid.UUID,
        current_user: User,
    ) -> AuditLogResponse:
        record = self.audit_repo.get_audit_log_by_id(db, log_id)
        if record is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Audit log record not found.",
            )

        if not self._is_admin(current_user) and record.actor_user_id != current_user.id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You do not have permission to view this audit record.",
            )
        return AuditLogResponse.model_validate(record)

    def list_security_events(
        self,
        db: Session,
        *,
        category: str | None,
        severity: str | None,
        event_status: str | None,
        user_id: uuid.UUID | None,
        date_from: datetime | None,
        date_to: datetime | None,
        sort_order: Literal["asc", "desc"],
        page: int,
        page_size: int,
    ) -> PaginatedResponse[SecurityEventResponse]:
        items, total = self.audit_repo.list_security_events(
            db,
            category=category,
            severity=severity,
            status=event_status,
            user_id=user_id,
            date_from=date_from,
            date_to=date_to,
            sort_order=sort_order,
            page=page,
            page_size=page_size,
        )
        total_pages = math.ceil(total / page_size) if total > 0 else 0
        return PaginatedResponse(
            items=[SecurityEventResponse.model_validate(item) for item in items],
            total=total,
            page=page,
            page_size=page_size,
            total_pages=total_pages,
        )

    def get_security_event(
        self,
        db: Session,
        *,
        event_id: uuid.UUID,
    ) -> SecurityEventResponse:
        event = self.audit_repo.get_security_event_by_id(db, event_id)
        if event is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Security event not found.",
            )
        return SecurityEventResponse.model_validate(event)

    def update_security_event(
        self,
        db: Session,
        *,
        event_id: uuid.UUID,
        admin_user: User,
        payload: SecurityEventUpdateRequest,
        ip_address: str | None,
        user_agent: str | None,
        request_id: str | None,
    ) -> SecurityEventResponse:
        event = self.audit_repo.get_security_event_by_id(db, event_id)
        if event is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Security event not found.",
            )

        now = datetime.now(timezone.utc)
        previous_status = event.status
        event.status = payload.status

        if payload.status in ("resolved", "dismissed"):
            event.resolved_at = now
            event.resolved_by = admin_user.id
        else:
            event.resolved_at = None
            event.resolved_by = None

        if payload.resolution_note is not None:
            merged_details = dict(event.details or {})
            merged_details["resolution_note"] = payload.resolution_note
            event.details = merged_details

        record_audit_event(
            db,
            actor=admin_user,
            event_type="security.event_updated",
            resource_type="security_event",
            resource_id=str(event.id),
            action="update_status",
            outcome="success",
            ip_address=ip_address,
            user_agent=user_agent,
            request_id=request_id,
            details={
                "previous_status": previous_status,
                "new_status": payload.status,
            },
        )
        db.commit()
        db.refresh(event)
        return SecurityEventResponse.model_validate(event)

