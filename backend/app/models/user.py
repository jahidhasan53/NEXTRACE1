import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Integer,
    String,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.audit_log import AuditLog
    from app.models.email_change_token import EmailChangeToken
    from app.models.permission_event import PermissionEvent
    from app.models.refresh_session import PasswordResetToken, RefreshSession
    from app.models.role import UserRole
    from app.models.security_event import SecurityEvent
    from app.models.testing_session import TestingSession


class User(Base, TimestampMixin):
    """Platform user account storing Argon2 hashes (never plaintext passwords)."""

    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint("length(trim(username)) >= 3", name="username_min_length"),
        CheckConstraint("length(trim(email)) >= 5", name="email_min_length"),
        CheckConstraint(
            "status IN ('active', 'inactive', 'suspended', 'pending_verification', 'locked')",
            name="valid_status",
        ),
        CheckConstraint("failed_login_attempts >= 0", name="non_negative_failed_attempts"),
        CheckConstraint("token_version >= 1", name="positive_token_version"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    username: Mapped[str] = mapped_column(String(50), unique=True, nullable=False, index=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False, index=True)
    full_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)

    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="active", index=True
    )
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    is_verified: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    failed_login_attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    locked_until: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    last_login_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    password_changed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    token_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)

    user_roles: Mapped[list["UserRole"]] = relationship(
        "UserRole",
        back_populates="user",
        foreign_keys="UserRole.user_id",
        cascade="all, delete-orphan",
    )
    testing_sessions: Mapped[list["TestingSession"]] = relationship(
        "TestingSession",
        back_populates="user",
        passive_deletes=True,
    )
    permission_events: Mapped[list["PermissionEvent"]] = relationship(
        "PermissionEvent",
        back_populates="user",
        passive_deletes=True,
    )
    audit_logs: Mapped[list["AuditLog"]] = relationship(
        "AuditLog",
        back_populates="actor",
        foreign_keys="AuditLog.actor_user_id",
        passive_deletes=True,
    )
    security_events: Mapped[list["SecurityEvent"]] = relationship(
        "SecurityEvent",
        back_populates="user",
        foreign_keys="SecurityEvent.user_id",
        passive_deletes=True,
    )
    refresh_sessions: Mapped[list["RefreshSession"]] = relationship(
        "RefreshSession",
        back_populates="user",
        cascade="all, delete-orphan",
    )
    password_reset_tokens: Mapped[list["PasswordResetToken"]] = relationship(
        "PasswordResetToken",
        back_populates="user",
        cascade="all, delete-orphan",
    )
    email_change_tokens: Mapped[list["EmailChangeToken"]] = relationship(
        "EmailChangeToken",
        back_populates="user",
        cascade="all, delete-orphan",
    )

