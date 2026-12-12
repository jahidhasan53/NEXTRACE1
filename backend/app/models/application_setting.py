import uuid
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    ForeignKey,
    String,
    Text,
    Uuid,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.user import User

JSON_VARIANT = JSON().with_variant(JSONB(), "postgresql")


class ApplicationSetting(Base, TimestampMixin):
    """Configurable platform runtime and privacy/retention settings."""

    __tablename__ = "application_settings"
    __table_args__ = (
        CheckConstraint("length(trim(key)) > 0", name="key_nonempty"),
        CheckConstraint(
            "value_type IN ('string', 'integer', 'boolean', 'json')",
            name="valid_value_type",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    key: Mapped[str] = mapped_column(String(100), unique=True, nullable=False, index=True)
    value: Mapped[dict[str, Any]] = mapped_column(JSON_VARIANT, nullable=False)
    value_type: Mapped[str] = mapped_column(String(20), nullable=False, default="string")
    description: Mapped[str | None] = mapped_column(String(255), nullable=True)
    is_sensitive: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    updated_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )

    updater: Mapped["User | None"] = relationship("User", foreign_keys=[updated_by])
