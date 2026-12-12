import math
import threading
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from typing import Literal

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.permissions import RoleName
from app.models.testing_session import TestingSession
from app.models.user import User
from app.repositories.session_repository import SessionRepository
from app.repositories.user_repository import UserRepository
from app.schemas.common import PaginatedResponse
from app.schemas.session import (
    SessionCreateRequest,
    SessionResponse,
    SessionUpdateRequest,
)
from app.services.audit_helper import ensure_utc, record_audit_event

_TERMINAL_STATES = frozenset({"COMPLETED", "CANCELLED", "EXPIRED"})

_SQLITE_USER_LOCKS_GUARD = threading.Lock()
_SQLITE_USER_LOCKS: dict[uuid.UUID, threading.Lock] = {}


@contextmanager
def _per_user_concurrency_guard(db: Session, user_id: uuid.UUID):
    """
    Serialize per-user active session checks across SQLite threads and PostgreSQL rows.
    """
    is_sqlite = db.bind is not None and db.bind.dialect.name == "sqlite"
    if not is_sqlite:
        yield
        return

    with _SQLITE_USER_LOCKS_GUARD:
        lock = _SQLITE_USER_LOCKS.setdefault(user_id, threading.Lock())
    with lock:
        yield


class SessionService:
    """Business logic for consent-based TestingSession lifecycle and limits."""

    def __init__(self, *, session_repo: SessionRepository | None = None) -> None:
        self.session_repo = session_repo or SessionRepository()

    @staticmethod
    def to_response(session: TestingSession) -> SessionResponse:
        return SessionResponse(
            id=session.id,
            name=session.title,
            description=session.description,
            user_id=session.user_id,
            session_type=session.test_scope,
            status=session.status,
            consent_confirmed=session.consent_confirmed,
            duration_minutes=session.duration_minutes,
            created_at=session.created_at,
            started_at=session.started_at,
            ended_at=session.ended_at,
            expires_at=session.expires_at,
            updated_at=session.updated_at,
        )

    def _expire_due(
        self,
        db: Session,
        *,
        now: datetime,
        user_id: uuid.UUID | None = None,
        actor: User | None = None,
        ip_address: str | None = None,
        user_agent: str | None = None,
        request_id: str | None = None,
    ) -> int:
        due_sessions = self.session_repo.find_due_expirations(
            db, now=now, user_id=user_id
        )
        for sess in due_sessions:
            sess.status = "EXPIRED"
            if sess.started_at is not None and sess.ended_at is None:
                sess.ended_at = now
            record_audit_event(
                db,
                actor=actor,
                event_type="session.expired",
                resource_type="testing_session",
                resource_id=str(sess.id),
                action="expire",
                outcome="success",
                ip_address=ip_address,
                user_agent=user_agent,
                request_id=request_id,
                details={"owner_user_id": str(sess.user_id)},
            )
        return len(due_sessions)

    @staticmethod
    def _is_admin(user: User) -> bool:
        return RoleName.ADMIN.value in set(UserRepository.extract_role_names(user))

    def _resolve_duration(self, requested: int | None, cfg: Settings) -> int:
        duration = (
            requested if requested is not None else cfg.DEFAULT_SESSION_DURATION_MINUTES
        )
        if duration > cfg.MAX_SESSION_DURATION_MINUTES:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=(
                    f"Session duration cannot exceed maximum of "
                    f"{cfg.MAX_SESSION_DURATION_MINUTES} minutes."
                ),
            )
        return duration

    def _get_session_with_auth(
        self,
        db: Session,
        *,
        session_id: uuid.UUID,
        current_user: User,
        allow_admin: bool = False,
        admin_purpose: str | None = None,
        ip_address: str | None = None,
        user_agent: str | None = None,
        request_id: str | None = None,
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
                record_audit_event(
                    db,
                    actor=current_user,
                    event_type="session.admin_accessed",
                    resource_type="testing_session",
                    resource_id=str(session.id),
                    action="admin_access",
                    outcome="success",
                    ip_address=ip_address,
                    user_agent=user_agent,
                    request_id=request_id,
                    details={
                        "owner_user_id": str(session.user_id),
                        "admin_purpose": admin_purpose.strip(),
                    },
                )
            else:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="You do not have permission to access this testing session.",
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
            db.refresh(session)
        elif session.user_id != current_user.id:
            db.commit()

        return session

    def create_session(
        self,
        db: Session,
        *,
        current_user: User,
        payload: SessionCreateRequest,
        cfg: Settings,
        ip_address: str | None,
        user_agent: str | None,
        request_id: str | None,
    ) -> SessionResponse:
        duration_minutes = self._resolve_duration(payload.duration_minutes, cfg)
        now = datetime.now(timezone.utc)

        with _per_user_concurrency_guard(db, current_user.id):
            self.session_repo.lock_user_for_session_op(db, current_user.id)
            self._expire_due(
                db,
                now=now,
                user_id=current_user.id,
                actor=current_user,
                ip_address=ip_address,
                user_agent=user_agent,
                request_id=request_id,
            )

            initial_status = "CREATED"
            started_at: datetime | None = None
            expires_at = now + timedelta(minutes=duration_minutes)

            if payload.auto_start:
                active_count = self.session_repo.count_active_for_user(
                    db, user_id=current_user.id
                )
                if active_count >= cfg.MAX_ACTIVE_SESSIONS_PER_USER:
                    db.commit()
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail=(
                            f"Maximum active session limit "
                            f"({cfg.MAX_ACTIVE_SESSIONS_PER_USER}) reached."
                        ),
                    )
                initial_status = "ACTIVE"
                started_at = now

            session = self.session_repo.create(
                db,
                user_id=current_user.id,
                title=payload.name,
                description=payload.description,
                test_scope=payload.session_type,
                status=initial_status,
                consent_confirmed=payload.consent_confirmed,
                duration_minutes=duration_minutes,
                started_at=started_at,
                expires_at=expires_at,
            )
            record_audit_event(
                db,
                actor=current_user,
                event_type="session.created",
                resource_type="testing_session",
                resource_id=str(session.id),
                action="create",
                outcome="success",
                ip_address=ip_address,
                user_agent=user_agent,
                request_id=request_id,
                details={
                    "session_type": session.test_scope,
                    "status": session.status,
                    "duration_minutes": duration_minutes,
                },
            )
            if payload.auto_start:
                record_audit_event(
                    db,
                    actor=current_user,
                    event_type="session.started",
                    resource_type="testing_session",
                    resource_id=str(session.id),
                    action="start",
                    outcome="success",
                    ip_address=ip_address,
                    user_agent=user_agent,
                    request_id=request_id,
                )
            db.commit()
            db.refresh(session)
            return self.to_response(session)

    def list_sessions(
        self,
        db: Session,
        *,
        current_user: User,
        include_all: bool,
        filter_user_id: uuid.UUID | None,
        admin_purpose: str | None,
        search: str | None,
        session_status: str | None,
        session_type: str | None,
        date_from: datetime | None,
        date_to: datetime | None,
        sort_by: Literal["created_at", "started_at", "status"],
        sort_order: Literal["asc", "desc"],
        page: int,
        page_size: int,
        ip_address: str | None,
        user_agent: str | None,
        request_id: str | None,
    ) -> PaginatedResponse[SessionResponse]:
        is_admin_scope = include_all or (
            filter_user_id is not None and filter_user_id != current_user.id
        )
        target_user_id: uuid.UUID | None = current_user.id

        if is_admin_scope:
            if not self._is_admin(current_user):
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Only administrators can query other users' sessions.",
                )
            if not admin_purpose or len(admin_purpose.strip()) < 5:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail=(
                        "Cross-user session queries require an explicit admin_purpose "
                        "(minimum 5 characters)."
                    ),
                )
            target_user_id = filter_user_id
            record_audit_event(
                db,
                actor=current_user,
                event_type="session.admin_listed",
                resource_type="testing_session",
                action="admin_list",
                outcome="success",
                ip_address=ip_address,
                user_agent=user_agent,
                request_id=request_id,
                details={
                    "target_user_id": str(filter_user_id) if filter_user_id else "all",
                    "admin_purpose": admin_purpose.strip(),
                },
            )

        now = datetime.now(timezone.utc)
        expired_count = self._expire_due(
            db,
            now=now,
            user_id=target_user_id,
            actor=current_user,
            ip_address=ip_address,
            user_agent=user_agent,
            request_id=request_id,
        )
        if expired_count > 0 or is_admin_scope:
            db.commit()

        items, total = self.session_repo.list_sessions(
            db,
            user_id=target_user_id,
            search=search,
            status=session_status,
            session_type=session_type,
            date_from=date_from,
            date_to=date_to,
            sort_by=sort_by,
            sort_order=sort_order,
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

    def get_session(
        self,
        db: Session,
        *,
        session_id: uuid.UUID,
        current_user: User,
        admin_purpose: str | None,
        ip_address: str | None,
        user_agent: str | None,
        request_id: str | None,
    ) -> SessionResponse:
        session = self._get_session_with_auth(
            db,
            session_id=session_id,
            current_user=current_user,
            allow_admin=True,
            admin_purpose=admin_purpose,
            ip_address=ip_address,
            user_agent=user_agent,
            request_id=request_id,
        )
        return self.to_response(session)

    def update_session(
        self,
        db: Session,
        *,
        session_id: uuid.UUID,
        current_user: User,
        payload: SessionUpdateRequest,
        ip_address: str | None,
        user_agent: str | None,
        request_id: str | None,
    ) -> SessionResponse:
        session = self._get_session_with_auth(
            db,
            session_id=session_id,
            current_user=current_user,
            allow_admin=False,
        )
        if session.status in _TERMINAL_STATES:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Cannot modify session in '{session.status}' state.",
            )

        now = datetime.now(timezone.utc)
        changed_fields: list[str] = []

        if "name" in payload.model_fields_set and payload.name is not None:
            if payload.name != session.title:
                session.title = payload.name
                changed_fields.append("name")

        if "description" in payload.model_fields_set:
            if payload.description != session.description:
                session.description = payload.description
                changed_fields.append("description")

        if payload.status is not None:
            if payload.status == "COMPLETED":
                if session.status != "ACTIVE" or session.started_at is None:
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail="Cannot complete a session that has not been started.",
                    )
                session.status = "COMPLETED"
                session.ended_at = now
                record_audit_event(
                    db,
                    actor=current_user,
                    event_type="session.completed",
                    resource_type="testing_session",
                    resource_id=str(session.id),
                    action="complete",
                    outcome="success",
                    ip_address=ip_address,
                    user_agent=user_agent,
                    request_id=request_id,
                )
            elif payload.status == "CANCELLED":
                session.status = "CANCELLED"
                if session.started_at is not None and session.ended_at is None:
                    session.ended_at = now
                record_audit_event(
                    db,
                    actor=current_user,
                    event_type="session.cancelled",
                    resource_type="testing_session",
                    resource_id=str(session.id),
                    action="cancel",
                    outcome="success",
                    ip_address=ip_address,
                    user_agent=user_agent,
                    request_id=request_id,
                )
            changed_fields.append("status")

        if changed_fields and payload.status is None:
            record_audit_event(
                db,
                actor=current_user,
                event_type="session.updated",
                resource_type="testing_session",
                resource_id=str(session.id),
                action="update",
                outcome="success",
                ip_address=ip_address,
                user_agent=user_agent,
                request_id=request_id,
                details={"changed_fields": changed_fields},
            )

        if changed_fields:
            db.commit()
            db.refresh(session)

        return self.to_response(session)

    def start_session(
        self,
        db: Session,
        *,
        session_id: uuid.UUID,
        current_user: User,
        cfg: Settings,
        ip_address: str | None,
        user_agent: str | None,
        request_id: str | None,
    ) -> SessionResponse:
        now = datetime.now(timezone.utc)
        with _per_user_concurrency_guard(db, current_user.id):
            self.session_repo.lock_user_for_session_op(db, current_user.id)
            self._expire_due(
                db,
                now=now,
                user_id=current_user.id,
                actor=current_user,
                ip_address=ip_address,
                user_agent=user_agent,
                request_id=request_id,
            )

            session = self._get_session_with_auth(
                db,
                session_id=session_id,
                current_user=current_user,
                allow_admin=False,
            )
            if session.status != "CREATED":
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"Cannot start session in '{session.status}' state.",
                )

            active_count = self.session_repo.count_active_for_user(
                db, user_id=current_user.id
            )
            if active_count >= cfg.MAX_ACTIVE_SESSIONS_PER_USER:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=(
                        f"Maximum active session limit "
                        f"({cfg.MAX_ACTIVE_SESSIONS_PER_USER}) reached."
                    ),
                )

            session.status = "ACTIVE"
            session.started_at = now
            session.expires_at = now + timedelta(minutes=session.duration_minutes)

            record_audit_event(
                db,
                actor=current_user,
                event_type="session.started",
                resource_type="testing_session",
                resource_id=str(session.id),
                action="start",
                outcome="success",
                ip_address=ip_address,
                user_agent=user_agent,
                request_id=request_id,
            )
            db.commit()
            db.refresh(session)
            return self.to_response(session)

    def end_session(
        self,
        db: Session,
        *,
        session_id: uuid.UUID,
        current_user: User,
        ip_address: str | None,
        user_agent: str | None,
        request_id: str | None,
    ) -> SessionResponse:
        session = self._get_session_with_auth(
            db,
            session_id=session_id,
            current_user=current_user,
            allow_admin=False,
        )
        if session.status != "ACTIVE" or session.started_at is None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Cannot end session in '{session.status}' state.",
            )

        now = datetime.now(timezone.utc)
        session.status = "COMPLETED"
        session.ended_at = now

        record_audit_event(
            db,
            actor=current_user,
            event_type="session.completed",
            resource_type="testing_session",
            resource_id=str(session.id),
            action="end",
            outcome="success",
            ip_address=ip_address,
            user_agent=user_agent,
            request_id=request_id,
        )
        db.commit()
        db.refresh(session)
        return self.to_response(session)

    def delete_session(
        self,
        db: Session,
        *,
        session_id: uuid.UUID,
        current_user: User,
        admin_purpose: str | None,
        ip_address: str | None,
        user_agent: str | None,
        request_id: str | None,
    ) -> None:
        session = self._get_session_with_auth(
            db,
            session_id=session_id,
            current_user=current_user,
            allow_admin=True,
            admin_purpose=admin_purpose,
            ip_address=ip_address,
            user_agent=user_agent,
            request_id=request_id,
        )
        now = datetime.now(timezone.utc)
        if session.status == "ACTIVE":
            session.status = "CANCELLED"
            if session.started_at is not None and session.ended_at is None:
                session.ended_at = now
        elif session.status == "CREATED":
            session.status = "CANCELLED"

        session.is_deleted = True
        session.deleted_at = now

        record_audit_event(
            db,
            actor=current_user,
            event_type="session.deleted",
            resource_type="testing_session",
            resource_id=str(session.id),
            action="delete",
            outcome="success",
            ip_address=ip_address,
            user_agent=user_agent,
            request_id=request_id,
            details={"owner_user_id": str(session.user_id)},
        )
        db.commit()

    def cleanup_expired_sessions(
        self,
        db: Session,
        *,
        admin_user: User,
        ip_address: str | None,
        user_agent: str | None,
        request_id: str | None,
    ) -> int:
        now = datetime.now(timezone.utc)
        count = self._expire_due(
            db,
            now=now,
            user_id=None,
            actor=admin_user,
            ip_address=ip_address,
            user_agent=user_agent,
            request_id=request_id,
        )
        db.commit()
        return count

