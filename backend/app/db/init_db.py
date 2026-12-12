from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.logging import get_logger
from app.core.permissions import RoleName
from app.models.application_setting import ApplicationSetting
from app.models.role import Role

logger = get_logger(__name__)

_DEFAULT_ROLES: tuple[dict[str, object], ...] = (
    {
        "name": RoleName.ADMIN.value,
        "description": "Platform administrator with authorized system and security oversight.",
        "is_system": True,
    },
    {
        "name": RoleName.USER.value,
        "description": "Standard authenticated user for consent-based security testing.",
        "is_system": True,
    },
)


def _default_settings() -> tuple[dict[str, object], ...]:
    return (
        {
            "key": "data_retention_days",
            "value": {"days": settings.DATA_RETENTION_DAYS},
            "value_type": "integer",
            "description": "Default retention period in days for permission test metadata.",
            "is_sensitive": False,
        },
        {
            "key": "store_camera_media",
            "value": {"enabled": False},
            "value_type": "boolean",
            "description": "Prohibit storing raw camera frames or media captures by default.",
            "is_sensitive": False,
        },
        {
            "key": "store_precise_location",
            "value": {"enabled": False},
            "value_type": "boolean",
            "description": "Prohibit storing precise GPS coordinates by default.",
            "is_sensitive": False,
        },
        {
            "key": "require_explicit_consent",
            "value": {"enabled": True},
            "value_type": "boolean",
            "description": "Enforce explicit browser user consent before any permission test.",
            "is_sensitive": False,
        },
    )


def seed_roles(db: Session) -> dict[str, Role]:
    """Idempotently ensure default RBAC roles exist."""
    existing = {
        role.name: role for role in db.scalars(select(Role)).all()
    }
    created_count = 0
    for item in _DEFAULT_ROLES:
        role_name = str(item["name"])
        if role_name not in existing:
            role = Role(
                name=role_name,
                description=str(item["description"]),
                is_system=bool(item["is_system"]),
            )
            db.add(role)
            existing[role_name] = role
            created_count += 1
    if created_count:
        db.flush()
    return existing


def seed_application_settings(db: Session) -> dict[str, ApplicationSetting]:
    """Idempotently ensure baseline privacy and retention settings exist."""
    existing = {
        setting.key: setting for setting in db.scalars(select(ApplicationSetting)).all()
    }
    created_count = 0
    for item in _default_settings():
        key = str(item["key"])
        if key not in existing:
            setting = ApplicationSetting(
                key=key,
                value=item["value"],  # type: ignore[arg-type]
                value_type=str(item["value_type"]),
                description=str(item["description"]),
                is_sensitive=bool(item["is_sensitive"]),
            )
            db.add(setting)
            existing[key] = setting
            created_count += 1
    if created_count:
        db.flush()
    return existing


def init_db(db: Session) -> None:
    """Seed baseline RBAC roles and default application settings idempotently."""
    seed_roles(db)
    seed_application_settings(db)
    db.commit()
    logger.info("Baseline roles and application settings initialized.")
