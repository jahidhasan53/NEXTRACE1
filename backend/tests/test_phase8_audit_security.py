from collections.abc import Generator
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import Session, sessionmaker

import app.models  # noqa: F401
from app.core.config import Settings
from app.core.permissions import RoleName
from app.db.base import Base
from app.db.init_db import init_db
from app.db.session import get_db
from app.main import create_application
from app.models import AuditLog, Role, SecurityEvent, User, UserRole
from app.services.audit_helper import record_audit_event, record_security_event

STRONG_PW = "Strong!Pass#2026"


def _make_sqlite_engine(db_path: Path):
    engine = create_engine(
        f"sqlite:///{db_path}",
        connect_args={"check_same_thread": False},
    )

    @event.listens_for(engine, "connect")
    def _enable_sqlite_fk(dbapi_connection, _connection_record) -> None:
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    return engine


@pytest.fixture
def audit_env(
    tmp_path: Path,
) -> Generator[tuple[FastAPI, TestClient, sessionmaker, Settings], None, None]:
    """Isolated SQLite app environment for Phase 8 audit & security event tests."""
    db_path = tmp_path / "phase8_audit.db"
    engine = _make_sqlite_engine(db_path)
    Base.metadata.create_all(bind=engine)
    session_factory = sessionmaker(
        autocommit=False, autoflush=False, expire_on_commit=False, bind=engine
    )

    with session_factory() as db:
        init_db(db)

    cfg = Settings(
        ENVIRONMENT="testing",
        DEBUG=False,
        DATABASE_URL=f"sqlite:///{db_path}",
        SECRET_KEY="phase8_test_secret_key_with_sufficient_entropy_32chars",
        CORS_ORIGINS="http://localhost:5173",
        RATE_LIMIT_DEFAULT_PER_MINUTE=500,
        RATE_LIMIT_LOGIN_PER_MINUTE=20,
    )
    app = create_application(cfg)

    def _override_get_db() -> Generator[Session, None, None]:
        db = session_factory()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _override_get_db

    with TestClient(app) as client:
        yield app, client, session_factory, cfg

    app.dependency_overrides.clear()
    engine.dispose()


def _register(client: TestClient, *, username: str, email: str) -> dict:
    res = client.post(
        "/api/v1/auth/register",
        json={"username": username, "email": email, "password": STRONG_PW},
    )
    assert res.status_code == 201, res.text
    return res.json()


def _login_headers(client: TestClient, identifier: str) -> dict[str, str]:
    res = client.post(
        "/api/v1/auth/login",
        json={"identifier": identifier, "password": STRONG_PW},
    )
    assert res.status_code == 200, res.text
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def _promote_to_admin(session_factory: sessionmaker, email: str) -> None:
    with session_factory() as db:
        user = db.scalar(select(User).where(User.email == email))
        admin_role = db.scalar(select(Role).where(Role.name == RoleName.ADMIN.value))
        assert user is not None and admin_role is not None
        db.add(UserRole(user_id=user.id, role_id=admin_role.id))
        db.commit()


def test_audit_log_rbac_scoping_and_secret_redaction(audit_env) -> None:
    """Users only see own audit records; admins see all; secrets in details are redacted."""
    _app, client, session_factory, _cfg = audit_env
    _register(client, username="admin_a", email="admin@example.com")
    _promote_to_admin(session_factory, "admin@example.com")
    alice = _register(client, username="alice_a", email="alice@example.com")
    bob = _register(client, username="bob_a", email="bob@example.com")

    alice_headers = _login_headers(client, "alice@example.com")
    admin_headers = _login_headers(client, "admin@example.com")

    with session_factory() as db:
        bob_user = db.scalar(select(User).where(User.email == "bob@example.com"))
        record_audit_event(
            db,
            actor=bob_user,
            event_type="auth.sensitive_check",
            resource_type="user",
            resource_id=str(bob["id"]),
            action="verify",
            outcome="success",
            details={"access_token": "raw_jwt_leak", "note": "safe_value"},
        )
        db.commit()
        bob_log = db.scalar(
            select(AuditLog).where(AuditLog.event_type == "auth.sensitive_check")
        )
        assert bob_log is not None
        assert bob_log.details == {"access_token": "[REDACTED]", "note": "safe_value"}
        bob_log_id = str(bob_log.id)

    # Unauthenticated -> 401
    assert client.get("/api/v1/audit/").status_code == 401

    # Alice sees only her own audit logs
    alice_logs = client.get("/api/v1/audit/", headers=alice_headers)
    assert alice_logs.status_code == 200
    assert all(item["actor_user_id"] == alice["id"] for item in alice_logs.json()["items"])

    # Alice cannot query Bob's actor_user_id or Bob's log_id
    assert (
        client.get(
            f"/api/v1/audit/?actor_user_id={bob['id']}", headers=alice_headers
        ).status_code
        == 403
    )
    assert client.get(f"/api/v1/audit/{bob_log_id}", headers=alice_headers).status_code == 403

    # Admin sees all and can filter
    admin_all = client.get(
        "/api/v1/audit/?event_type=auth.sensitive_check&outcome=success",
        headers=admin_headers,
    )
    assert admin_all.status_code == 200
    assert admin_all.json()["total"] == 1
    assert admin_all.json()["items"][0]["details"]["access_token"] == "[REDACTED]"

    admin_single = client.get(f"/api/v1/audit/{bob_log_id}", headers=admin_headers)
    assert admin_single.status_code == 200


def test_security_events_admin_only_and_triage_workflow(audit_env) -> None:
    """Only admins can view/manage security events; status updates create audit logs."""
    _app, client, session_factory, _cfg = audit_env
    _register(client, username="admin_a", email="admin@example.com")
    _promote_to_admin(session_factory, "admin@example.com")
    alice = _register(client, username="alice_a", email="alice@example.com")

    alice_headers = _login_headers(client, "alice@example.com")
    admin_headers = _login_headers(client, "admin@example.com")

    with session_factory() as db:
        record_security_event(
            db,
            category="idor_attempt",
            severity="high",
            title="Unauthorized resource probe detected",
            description="Repeated cross-user access attempts blocked.",
            source_ip="127.0.0.1",
            details={"attempts": 3},
        )
        db.commit()
        sec = db.scalar(select(SecurityEvent))
        assert sec is not None
        sec_id = str(sec.id)

    # Non-admin blocked
    assert client.get("/api/v1/security/events", headers=alice_headers).status_code == 403
    assert (
        client.get(f"/api/v1/security/events/{sec_id}", headers=alice_headers).status_code
        == 403
    )
    assert (
        client.patch(
            f"/api/v1/security/events/{sec_id}",
            headers=alice_headers,
            json={"status": "resolved"},
        ).status_code
        == 403
    )
    assert alice["id"]

    # Admin lists & filters
    listed = client.get(
        "/api/v1/security/events?severity=high&status=open",
        headers=admin_headers,
    )
    assert listed.status_code == 200
    assert listed.json()["total"] == 1

    # Admin triages -> investigating -> resolved
    inv = client.patch(
        f"/api/v1/security/events/{sec_id}",
        headers=admin_headers,
        json={"status": "investigating", "resolution_note": "Reviewing audit trail"},
    )
    assert inv.status_code == 200
    assert inv.json()["status"] == "investigating"
    assert inv.json()["resolved_at"] is None

    res = client.patch(
        f"/api/v1/security/events/{sec_id}",
        headers=admin_headers,
        json={"status": "resolved", "resolution_note": "Blocked and verified"},
    )
    assert res.status_code == 200
    assert res.json()["status"] == "resolved"
    assert res.json()["resolved_at"] is not None
    assert res.json()["details"]["resolution_note"] == "Blocked and verified"

    with session_factory() as db:
        triage_audits = db.scalars(
            select(AuditLog).where(AuditLog.event_type == "security.event_updated")
        ).all()
        assert len(triage_audits) == 2

