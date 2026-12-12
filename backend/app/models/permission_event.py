import uuid
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.testing_session import TestingSession
    from app.models.user import User

JSON_VARIANT = JSON().with_variant(JSONB(), "postgresql")


class PermissionEvent(Base, TimestampMixin):
    """
    Consent-based browser permission testing event.

    Data minimization: stores permission status and minimized test metadata only.
    Never stores raw camera media or precise GPS coordinates by default.
    """

    __tablename__ = "permission_events"
    __table_args__ = (
        CheckConstraint(
            "permission_type IN ('CAMERA', 'GPS', 'camera', 'location')",
            name="valid_permission_type",
        ),
        CheckConstraint(
            "action IN ("
            "'REQUESTED', 'GRANTED', 'DENIED', 'DISMISSED', 'UNAVAILABLE', "
            "'TIMEOUT', 'REVOKED', 'STOPPED', 'CLEARED', 'ERROR', "
            "'requested', 'granted', 'denied', 'revoked', 'stopped', 'cleared'"
            ")",
            name="valid_action",
        ),
        CheckConstraint(
            "permission_status IN ("
            "'PROMPT', 'GRANTED', 'DENIED', 'DISMISSED', 'UNAVAILABLE', "
            "'TIMEOUT', 'REVOKED', 'STOPPED', 'CLEARED', 'ERROR', "
            "'prompt', 'granted', 'denied', 'stopped', 'cleared', 'error'"
            ")",
            name="valid_permission_status",
        ),
        UniqueConstraint(
            "session_id",
            "client_event_id",
            name="uq_permission_events_session_client_event",
        ),
        Index(
            "ix_permission_events_user_type_recorded",
            "user_id",
            "permission_type",
            "recorded_at",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    session_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("testing_sessions.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    permission_type: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    action: Mapped[str] = mapped_column(String(30), nullable=False)
    permission_status: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    user_initiated: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    consent_given: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    client_event_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    metadata_json: Mapped[dict[str, Any] | None] = mapped_column(
        JSON_VARIANT, nullable=True
    )
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        index=True,
    )
    expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, index=True
    )
    cleared_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    user: Mapped["User"] = relationship("User", back_populates="permission_events")
    session: Mapped["TestingSession | None"] = relationship(
        "TestingSession", back_populates="permission_events"
    )
