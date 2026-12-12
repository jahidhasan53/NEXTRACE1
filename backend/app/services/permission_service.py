import math
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.permissions import RoleName
from app.middleware.rate_limit import rate_limiter
from app.models.application_setting import ApplicationSetting
from app.models.permission_event import PermissionEvent
from app.models.testing_session import TestingSession
from app.models.user import User
from app.repositories.permission_repository import PermissionRepository
from app.repositories.session_repository import SessionRepository
from app.repositories.user_repository import UserRepository
from app.schemas.common import PaginatedResponse
from app.schemas.permission import (
    PermissionEventCreateRequest,
    PermissionEventResponse,
    PermissionStatusSummaryResponse,
)
from app.services.audit_helper import ensure_utc, record_audit_event

_EVENT_TO_STATUS: dict[str, str] = {
    "REQUESTED": "PROMPT",
    "GRANTED": "GRANTED",
    "DENIED": "DENIED",
    "DISMISSED": "DISMISSED",
    "UNAVAILABLE": "UNAVAILABLE",
    "TIMEOUT": "TIMEOUT",
    "REVOKED": "REVOKED",
    "STOPPED": "STOPPED",
    "CLEARED": "CLEARED",
    "ERROR": "ERROR",
}


class PermissionService:
    """Business logic for explicit, consent-based Camera and GPS permission testing."""

    def __init__(
        self,
        *,
        permission_repo: PermissionRepository | None = None,
        session_repo: SessionRepository | None = None,
    ) -> None:
        self.permission_repo = permission_repo or PermissionRepository()
        self.session_repo = session_repo or SessionRepository()

    @staticmethod
    def to_response(event: PermissionEvent) -> PermissionEventResponse:
        return PermissionEventResponse(
            id=event.id,
            session_id=event.session_id,
            user_id=event.user_id,
            permission_type=event.permission_type,
            event_type=event.action,
            permission_status=event.permission_status,
            consent_given=event.consent_given,
            user_initiated=event.user_initiated,
            client_event_id=event.client_event_id,
            event_metadata=event.metadata_json,
            created_at=event.created_at,
            expires_at=event.expires_at,
            cleared_at=event.cleared_at,
        )

    @staticmethod
    def _is_admin(user: User) -> bool:
        return RoleName.ADMIN.value in set(UserRepository.extract_role_names(user))

    def _get_retention_days(self, db: Session, cfg: Settings) -> int:
        setting = db.scalar(
            select(ApplicationSetting).where(
                ApplicationSetting.key == "data_retention_days"
            )
        )
        if setting and isinstance(setting.value, dict):
            days = setting.value.get("days")
            if isinstance(days, int) and 1 <= days <= 3650:
                return days
        return cfg.DATA_RETENTION_DAYS

    def _load_owned_session(
        self,
        db: Session,
        *,
        session_id: uuid.UUID,
        current_user: User,
        allow_admin: bool,
        admin_purpose: str | None = None,
    ) -> TestingSession:
        session = self.session_repo.get_by_id(db, session_id)
        if session is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Testing session not found.",
            )

        if session.user_id != current_user.id:
            if allow_admin and self._is_admin(current_user):
                if not admin_purpose or len(admin_purpose.strip()) < 5:
                    raise HTTPException(
                        status_code=status.HTTP_403_FORBIDDEN,
                        detail=(
                            "Administrative access to another user's session requires "
                            "an explicit admin_purpose (minimum 5 characters)."
                        ),
                    )
            else:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="You do not have permission to access this testing session.",
                )

        return session

    @staticmethod
    def _validate_scope_compatibility(
        *, test_scope: str, permission_type: str
    ) -> None:
        if test_scope == "camera_permission" and permission_type != "CAMERA":
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="This session is scoped exclusively for CAMERA permission testing.",
            )
        if test_scope == "location_permission" and permission_type != "GPS":
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="This session is scoped exclusively for GPS permission testing.",
            )

    def record_permission_event(
        self,
        db: Session,
        *,
        session_id: uuid.UUID,
        current_user: User,
        payload: PermissionEventCreateRequest,
        cfg: Settings,
        ip_address: str | None,
        user_agent: str | None,
        request_id: str | None,
    ) -> PermissionEventResponse:
        allowed, retry_after = rate_limiter.check(
            f"perm_event:{current_user.id}",
            limit=cfg.RATE_LIMIT_DEFAULT_PER_MINUTE,
            window_seconds=60,
        )
        if not allowed:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Too many permission events recorded. Please slow down.",
                headers={"Retry-After": str(retry_after)},
            )

        # Strictly owner-only: no user or admin can inject consent events into another user's session.
        session = self._load_owned_session(
            db,
            session_id=session_id,
            current_user=current_user,
            allow_admin=False,
        )

        now = datetime.now(timezone.utc)
        if (
            session.status in ("CREATED", "ACTIVE")
            and session.expires_at is not None
            and ensure_utc(session.expires_at) <= now
        ):
            session.status = "EXPIRED"
            if session.started_at is not None and session.ended_at is None:
                session.ended_at = now
            record_audit_event(
                db,
                actor=current_user,
                event_type="session.expired",
                resource_type="testing_session",
                resource_id=str(session.id),
                action="expire",
                outcome="success",
                ip_address=ip_address,
                user_agent=user_agent,
                request_id=request_id,
            )
            db.commit()
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Testing session has expired and cannot accept new permission events.",
            )

        if session.status != "ACTIVE":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Permission events can only be recorded for ACTIVE sessions (current: '{session.status}').",
            )

        self._validate_scope_compatibility(
            test_scope=session.test_scope,
            permission_type=payload.permission_type,
        )

        if payload.client_event_id:
            dup = self.permission_repo.get_by_client_event_id(
                db, session_id=session.id, client_event_id=payload.client_event_id
            )
            if dup is not None:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Duplicate permission event rejected.",
                )

        retention_days = self._get_retention_days(db, cfg)
        expires_at = now + timedelta(days=retention_days)
        perm_status = _EVENT_TO_STATUS[payload.event_type]
        cleared_at = now if payload.event_type == "CLEARED" else None

        try:
            event = self.permission_repo.create(
                db,
                session_id=session.id,
                user_id=current_user.id,
                permission_type=payload.permission_type,
                action=payload.event_type,
                permission_status=perm_status,
                user_initiated=payload.user_initiated,
                consent_given=payload.consent_given,
                client_event_id=payload.client_event_id,
                metadata_json=payload.event_metadata,
                recorded_at=now,
                expires_at=expires_at,
                cleared_at=cleared_at,
            )
            audit_event_name = (
                "permission.camera_event"
                if payload.permission_type == "CAMERA"
                else "permission.gps_event"
            )
            record_audit_event(
                db,
                actor=current_user,
                event_type=audit_event_name,
                resource_type="permission_event",
                resource_id=str(event.id),
                action=payload.event_type.lower(),
                outcome="success",
                ip_address=ip_address,
                user_agent=user_agent,
                request_id=request_id,
                details={
                    "session_id": str(session.id),
                    "permission_type": payload.permission_type,
                    "event_type": payload.event_type,
                    "consent_given": payload.consent_given,
                },
            )
            db.commit()
        except IntegrityError as exc:
            db.rollback()
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Duplicate permission event rejected.",
            ) from exc

        db.refresh(event)
        return self.to_response(event)

    def list_session_permission_events(
        self,
        db: Session,
        *,
        session_id: uuid.UUID,
        current_user: User,
        permission_type: str | None,
        event_type: str | None,
        admin_purpose: str | None,
        page: int,
        page_size: int,
        ip_address: str | None,
        user_agent: str | None,
        request_id: str | None,
    ) -> PaginatedResponse[PermissionEventResponse]:
        session = self._load_owned_session(
            db,
            session_id=session_id,
            current_user=current_user,
            allow_admin=True,
            admin_purpose=admin_purpose,
        )
        if session.user_id != current_user.id:
            record_audit_event(
                db,
                actor=current_user,
                event_type="permission.admin_viewed",
                resource_type="testing_session",
                resource_id=str(session.id),
                action="admin_list_permissions",
                outcome="success",
                ip_address=ip_address,
                user_agent=user_agent,
                request_id=request_id,
                details={
                    "owner_user_id": str(session.user_id),
                    "admin_purpose": (admin_purpose or "").strip(),
                },
            )
            db.commit()

        items, total = self.permission_repo.list_for_session(
            db,
            session_id=session.id,
            permission_type=permission_type,
            event_type=event_type,
            page=page,
            page_size=page_size,
        )
        total_pages = math.ceil(total / page_size) if total > 0 else 0
        return PaginatedResponse(
            items=[self.to_response(item) for item in items],
            total=total,
            page=page,
            page_size=page_size,
            total_pages=total_pages,
        )

    def get_latest_status(
        self,
        db: Session,
        *,
        current_user: User,
        permission_type: str,
        session_id: uuid.UUID | None,
    ) -> PermissionStatusSummaryResponse:
        if session_id is not None:
            self._load_owned_session(
                db,
                session_id=session_id,
                current_user=current_user,
                allow_admin=False,
            )

        aliases = (
            ("CAMERA", "camera") if permission_type == "CAMERA" else ("GPS", "location")
        )
        latest = self.permission_repo.get_latest_for_user(
            db,
            user_id=current_user.id,
            permission_types=aliases,
            session_id=session_id,
        )
        if latest is None:
            return PermissionStatusSummaryResponse(
                permission_type=permission_type,
                latest_event_type=None,
                latest_status=None,
                session_id=session_id,
                recorded_at=None,
                cleared_at=None,
            )
        return PermissionStatusSummaryResponse(
            permission_type=permission_type,
            latest_event_type=latest.action,
            latest_status=latest.permission_status,
            session_id=latest.session_id,
            recorded_at=latest.recorded_at,
            cleared_at=latest.cleared_at,
        )

    def clear_location_data(
        self,
        db: Session,
        *,
        session_id: uuid.UUID,
        current_user: User,
        client_event_id: str | None,
        cfg: Settings,
        ip_address: str | None,
        user_agent: str | None,
        request_id: str | None,
    ) -> int:
        session = self._load_owned_session(
            db,
            session_id=session_id,
            current_user=current_user,
            allow_admin=False,
        )
        if session.status != "ACTIVE":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Cannot clear permission events for session in '{session.status}' state.",
            )

        now = datetime.now(timezone.utc)
        if client_event_id:
            dup = self.permission_repo.get_by_client_event_id(
                db, session_id=session.id, client_event_id=client_event_id
            )
            if dup is not None:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Duplicate permission event rejected.",
                )

        cleared_count = self.permission_repo.clear_location_metadata(
            db,
            user_id=current_user.id,
            session_id=session.id,
            cleared_at=now,
        )
        retention_days = self._get_retention_days(db, cfg)
        try:
            self.permission_repo.create(
                db,
                session_id=session.id,
                user_id=current_user.id,
                permission_type="GPS",
                action="CLEARED",
                permission_status="CLEARED",
                user_initiated=True,
                consent_given=True,
                client_event_id=client_event_id,
                metadata_json={"cleared": True},
                recorded_at=now,
                expires_at=now + timedelta(days=retention_days),
                cleared_at=now,
            )
            record_audit_event(
                db,
                actor=current_user,
                event_type="permission.location_cleared",
                resource_type="testing_session",
                resource_id=str(session.id),
                action="clear_location",
                outcome="success",
                ip_address=ip_address,
                user_agent=user_agent,
                request_id=request_id,
                details={"cleared_events": cleared_count},
            )
            db.commit()
        except IntegrityError as exc:
            db.rollback()
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Duplicate permission event rejected.",
            ) from exc
        return cleared_count
