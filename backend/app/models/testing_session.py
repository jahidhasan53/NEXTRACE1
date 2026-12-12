import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    Uuid,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.permission_event import PermissionEvent
    from app.models.user import User

JSON_VARIANT = JSON().with_variant(JSONB(), "postgresql")


class TestingSession(Base, TimestampMixin):
    """Consent-based cybersecurity testing session owned by a specific user."""

    __tablename__ = "testing_sessions"
    __table_args__ = (
        CheckConstraint(
            "test_scope IN ('consent_check', 'camera_permission', 'location_permission', 'combined')",
            name="valid_test_scope",
        ),
        CheckConstraint(
            "status IN ('CREATED', 'ACTIVE', 'COMPLETED', 'CANCELLED', 'EXPIRED')",
            name="valid_status",
        ),
        CheckConstraint(
            "ended_at IS NULL OR (started_at IS NOT NULL AND ended_at >= started_at)",
            name="ended_after_started",
        ),
        CheckConstraint(
            "duration_minutes >= 1",
            name="positive_duration_minutes",
        ),
        Index(
            "ix_testing_sessions_user_status_started",
            "user_id",
            "status",
            "started_at",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    title: Mapped[str] = mapped_column(String(150), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    test_scope: Mapped[str] = mapped_column(
        String(50), nullable=False, default="consent_check"
    )
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="CREATED", index=True
    )
    consent_confirmed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    duration_minutes: Mapped[int] = mapped_column(
        Integer, nullable=False, default=60
    )
    started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    ended_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, index=True
    )
    is_deleted: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, index=True
    )
    deleted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    metadata_summary: Mapped[dict[str, Any] | None] = mapped_column(
        JSON_VARIANT, nullable=True
    )

    user: Mapped["User"] = relationship("User", back_populates="testing_sessions")
    permission_events: Mapped[list["PermissionEvent"]] = relationship(
        "PermissionEvent",
        back_populates="session",
        passive_deletes=True,
    )
