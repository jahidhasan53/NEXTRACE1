import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.models.permission_event import PermissionEvent


class PermissionRepository:
    """Data access layer for consent-based PermissionEvent records."""

    def get_by_client_event_id(
        self,
        db: Session,
        *,
        session_id: uuid.UUID,
        client_event_id: str,
    ) -> PermissionEvent | None:
        stmt = select(PermissionEvent).where(
            PermissionEvent.session_id == session_id,
            PermissionEvent.client_event_id == client_event_id,
        )
        return db.scalar(stmt)

    def create(
        self,
        db: Session,
        *,
        session_id: uuid.UUID,
        user_id: uuid.UUID,
        permission_type: str,
        action: str,
        permission_status: str,
        user_initiated: bool,
        consent_given: bool,
        client_event_id: str | None,
        metadata_json: dict[str, Any] | None,
        recorded_at: datetime,
        expires_at: datetime | None,
        cleared_at: datetime | None = None,
    ) -> PermissionEvent:
        event = PermissionEvent(
            session_id=session_id,
            user_id=user_id,
            permission_type=permission_type,
            action=action,
            permission_status=permission_status,
            user_initiated=user_initiated,
            consent_given=consent_given,
            client_event_id=client_event_id,
            metadata_json=metadata_json,
            recorded_at=recorded_at,
            expires_at=expires_at,
            cleared_at=cleared_at,
        )
        db.add(event)
        db.flush()
        return event

    def list_for_session(
        self,
        db: Session,
        *,
        session_id: uuid.UUID,
        permission_type: str | None = None,
        event_type: str | None = None,
        page: int = 1,
        page_size: int = 20,
    ) -> tuple[list[PermissionEvent], int]:
        base_stmt = select(PermissionEvent).where(
            PermissionEvent.session_id == session_id
        )
        if permission_type is not None:
            base_stmt = base_stmt.where(
                func.upper(PermissionEvent.permission_type) == permission_type.upper()
            )
        if event_type is not None:
            base_stmt = base_stmt.where(
                func.upper(PermissionEvent.action) == event_type.upper()
            )

        total = int(
            db.scalar(select(func.count()).select_from(base_stmt.subquery())) or 0
        )

        items_stmt = (
            base_stmt.order_by(
                PermissionEvent.recorded_at.desc(),
                PermissionEvent.id.asc(),
            )
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        items = list(db.scalars(items_stmt).all())
        return items, total

    def get_latest_for_user(
        self,
        db: Session,
        *,
        user_id: uuid.UUID,
        permission_types: tuple[str, ...],
        session_id: uuid.UUID | None = None,
    ) -> PermissionEvent | None:
        stmt = select(PermissionEvent).where(
            PermissionEvent.user_id == user_id,
            PermissionEvent.permission_type.in_(permission_types),
        )
        if session_id is not None:
            stmt = stmt.where(PermissionEvent.session_id == session_id)

        stmt = stmt.order_by(
            PermissionEvent.recorded_at.desc(),
            PermissionEvent.created_at.desc(),
        ).limit(1)
        return db.scalar(stmt)

    def clear_location_metadata(
        self,
        db: Session,
        *,
        user_id: uuid.UUID,
        session_id: uuid.UUID | None,
        cleared_at: datetime,
    ) -> int:
        stmt = (
            update(PermissionEvent)
            .where(
                PermissionEvent.user_id == user_id,
                PermissionEvent.permission_type.in_(("GPS", "location")),
                PermissionEvent.cleared_at.is_(None),
            )
            .values(
                metadata_json={"cleared": True},
                cleared_at=cleared_at,
                updated_at=cleared_at,
            )
        )
        if session_id is not None:
            stmt = stmt.where(PermissionEvent.session_id == session_id)

        return int(db.execute(stmt).rowcount or 0)

