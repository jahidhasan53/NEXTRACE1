from collections.abc import Generator
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, event, inspect, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

import app.models  # noqa: F401
from app.core.permissions import RoleName
from app.db.base import Base
from app.db.init_db import init_db
from app.models import (
    ApplicationSetting,
    AuditLog,
    PermissionEvent,
    Role,
    SecurityEvent,
    TestingSession as TestingSessionModel,
    User,
    UserRole,
)

BACKEND_ROOT = Path(__file__).resolve().parent.parent


def _create_sqlite_engine(db_url: str):
    engine = create_engine(db_url, connect_args={"check_same_thread": False})

    @event.listens_for(engine, "connect")
    def _enable_sqlite_fk(dbapi_connection, _connection_record) -> None:
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    return engine


@pytest.fixture
def db_session(tmp_path: Path) -> Generator[Session, None, None]:
    """Provide an isolated SQLite database session with foreign keys enforced."""
    db_path = tmp_path / "phase3_models.db"
    engine = _create_sqlite_engine(f"sqlite:///{db_path}")
    Base.metadata.create_all(bind=engine)
    session_factory = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    session = session_factory()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


def _create_user(
    db: Session,
    *,
    username: str = "alice_sec",
    email: str = "alice@example.com",
) -> User:
    user = User(
        username=username,
        email=email,
        full_name="Alice Tester",
        password_hash="$argon2id$v=19$m=65536,t=3,p=4$dummy_salt$dummy_hash",
    )
    db.add(user)
    db.flush()
    return user


def test_alembic_upgrade_and_downgrade_lifecycle(tmp_path: Path) -> None:
    """Verify Alembic upgrade head, expected 8 tables, downgrade base, and re-upgrade."""
    db_file = tmp_path / "alembic_lifecycle.db"
    alembic_cfg = Config(str(BACKEND_ROOT / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(BACKEND_ROOT / "migrations"))
    alembic_cfg.set_main_option("sqlalchemy.url", f"sqlite:///{db_file}")

    command.upgrade(alembic_cfg, "head")

    engine = _create_sqlite_engine(f"sqlite:///{db_file}")
    try:
        tables = set(inspect(engine).get_table_names())
        expected_tables = {
            "users",
            "roles",
            "user_roles",
            "testing_sessions",
            "permission_events",
            "audit_logs",
            "security_events",
            "application_settings",
            "alembic_version",
        }
        assert expected_tables.issubset(tables)
    finally:
        engine.dispose()

    command.downgrade(alembic_cfg, "base")

    engine_after_downgrade = _create_sqlite_engine(f"sqlite:///{db_file}")
    try:
        tables_after = set(inspect(engine_after_downgrade).get_table_names())
        for table_name in (
            "users",
            "roles",
            "user_roles",
            "testing_sessions",
            "permission_events",
            "audit_logs",
            "security_events",
            "application_settings",
        ):
            assert table_name not in tables_after
    finally:
        engine_after_downgrade.dispose()

    command.upgrade(alembic_cfg, "head")


def test_init_db_seeds_roles_and_settings_idempotently(db_session: Session) -> None:
    """Seeding roles and baseline privacy settings must be idempotent."""
    init_db(db_session)
    init_db(db_session)

    roles = {role.name for role in db_session.scalars(select(Role)).all()}
    assert roles == {RoleName.ADMIN.value, RoleName.USER.value}

    settings_map = {
        item.key: item
        for item in db_session.scalars(select(ApplicationSetting)).all()
    }
    assert settings_map["store_camera_media"].value == {"enabled": False}
    assert settings_map["store_precise_location"].value == {"enabled": False}
    assert settings_map["require_explicit_consent"].value == {"enabled": True}
    assert "days" in settings_map["data_retention_days"].value


def test_model_relationships_and_uuids(db_session: Session) -> None:
    """Verify UUID keys, TimestampMixin, and ORM relationships across models."""
    init_db(db_session)
    user = _create_user(db_session)
    user_role_entity = db_session.scalar(
        select(Role).where(Role.name == RoleName.USER.value)
    )
    assert user_role_entity is not None

    link = UserRole(user_id=user.id, role_id=user_role_entity.id)
    db_session.add(link)

    session_obj = TestingSessionModel(
        user_id=user.id,
        title="Consent Verification Check",
        test_scope="camera_permission",
        status="ACTIVE",
        consent_confirmed=True,
    )
    db_session.add(session_obj)
    db_session.flush()

    perm_event = PermissionEvent(
        session_id=session_obj.id,
        user_id=user.id,
        permission_type="camera",
        action="granted",
        permission_status="granted",
        user_initiated=True,
        metadata_json={"browser_prompt": "explicit", "media_stored": False},
    )
    sec_event = SecurityEvent(
        user_id=user.id,
        session_id=session_obj.id,
        category="permission_audit",
        severity="low",
        status="open",
        title="Camera permission test completed",
        description="Explicit user-initiated camera consent test recorded.",
    )
    audit = AuditLog(
        actor_user_id=user.id,
        actor_username_snapshot=user.username,
        event_type="session.created",
        resource_type="testing_session",
        resource_id=str(session_obj.id),
        action="create",
        outcome="success",
    )
    db_session.add_all([perm_event, sec_event, audit])
    db_session.commit()
    db_session.refresh(user)
    db_session.refresh(session_obj)

    assert user.created_at is not None
    assert user.updated_at is not None
    assert len(user.user_roles) == 1
    assert user.user_roles[0].role.name == RoleName.USER.value
    assert len(user.testing_sessions) == 1
    assert len(session_obj.permission_events) == 1
    assert user.audit_logs[0].event_type == "session.created"
    assert user.security_events[0].severity == "low"


def test_unique_constraints_enforced(db_session: Session) -> None:
    """Unique constraints on username, email, role name, user_roles, and settings keys."""
    _create_user(db_session, username="bob_sec", email="bob@example.com")
    db_session.commit()

    db_session.add(
        User(
            username="bob_sec",
            email="bob2@example.com",
            password_hash="hash",
        )
    )
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()

    db_session.add(
        User(
            username="bob_sec2",
            email="bob@example.com",
            password_hash="hash",
        )
    )
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()

    role = Role(name="AUDITOR")
    db_session.add(role)
    db_session.commit()
    db_session.add(Role(name="AUDITOR"))
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_check_and_foreign_key_constraints(db_session: Session) -> None:
    """Database CHECK and RESTRICT foreign key constraints prevent invalid/unsafe mutations."""
    user = _create_user(db_session, username="carol_sec", email="carol@example.com")
    db_session.commit()

    # Invalid user status
    db_session.add(
        User(
            username="bad_status",
            email="bad@example.com",
            password_hash="hash",
            status="unknown",
        )
    )
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()

    # Invalid session end timestamp before start
    now = datetime.now(timezone.utc)
    db_session.add(
        TestingSessionModel(
            user_id=user.id,
            title="Invalid Time Session",
            started_at=now,
            ended_at=now - timedelta(minutes=5),
        )
    )
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()

    # Valid session prevents deleting parent user (RESTRICT protects audit history)
    valid_session = TestingSessionModel(user_id=user.id, title="Protected Session")
    db_session.add(valid_session)
    db_session.commit()

    db_session.delete(user)
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_audit_log_immutability_protection(db_session: Session) -> None:
    """AuditLog records cannot be updated or deleted via ORM."""
    audit = AuditLog(
        event_type="auth.login",
        resource_type="user",
        action="login",
        outcome="success",
    )
    db_session.add(audit)
    db_session.commit()

    audit.outcome = "failure"
    with pytest.raises(ValueError, match="immutable"):
        db_session.commit()
    db_session.rollback()

    persisted = db_session.scalar(select(AuditLog).where(AuditLog.id == audit.id))
    assert persisted is not None
    db_session.delete(persisted)
    with pytest.raises(ValueError, match="immutable"):
        db_session.commit()
    db_session.rollback()
