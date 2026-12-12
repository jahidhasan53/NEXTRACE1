from collections.abc import Generator
from datetime import datetime, timedelta, timezone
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
from app.models import Role, User, UserRole
from app.services.audit_helper import record_security_event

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
def report_env(
    tmp_path: Path,
) -> Generator[tuple[FastAPI, TestClient, sessionmaker, Settings], None, None]:
    """Isolated SQLite app environment for Phase 9 reporting tests."""
    db_path = tmp_path / "phase9_reports.db"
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
        SECRET_KEY="phase9_test_secret_key_with_sufficient_entropy_32chars",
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


def test_reports_user_scoping_admin_visibility_and_date_filters(report_env) -> None:
    """Verify /reports/summary, /reports/sessions, and /reports/security authorization & stats."""
    _app, client, session_factory, _cfg = report_env
    _register(client, username="admin_r", email="admin@example.com")
    _promote_to_admin(session_factory, "admin@example.com")
    alice = _register(client, username="alice_r", email="alice@example.com")
    bob = _register(client, username="bob_r", email="bob@example.com")

    alice_headers = _login_headers(client, "alice@example.com")
    bob_headers = _login_headers(client, "bob@example.com")
    admin_headers = _login_headers(client, "admin@example.com")

    # Alice creates & completes 1 session with 2 permission events
    s_alice = client.post(
        "/api/v1/sessions/",
        headers=alice_headers,
        json={"name": "Alice Report Sess", "session_type": "combined", "auto_start": True},
    ).json()
    client.post(
        f"/api/v1/sessions/{s_alice['id']}/permission-events",
        headers=alice_headers,
        json={"permission_type": "CAMERA", "event_type": "GRANTED", "consent_given": True},
    )
    client.post(
        f"/api/v1/sessions/{s_alice['id']}/permission-events",
        headers=alice_headers,
        json={"permission_type": "GPS", "event_type": "DENIED", "consent_given": True},
    )
    client.post(f"/api/v1/sessions/{s_alice['id']}/end", headers=alice_headers)

    # Bob creates 1 active session
    client.post(
        "/api/v1/sessions/",
        headers=bob_headers,
        json={"name": "Bob Report Sess", "session_type": "consent_check", "auto_start": True},
    )

    with session_factory() as db:
        record_security_event(
            db,
            category="auth_anomaly",
            severity="medium",
            title="Test security event",
            description="Sample event for report aggregation",
        )
        db.commit()

    # Unauthenticated -> 401
    assert client.get("/api/v1/reports/summary").status_code == 401

    # Alice summary is strictly scoped to Alice and hides security stats
    alice_sum = client.get("/api/v1/reports/summary", headers=alice_headers)
    assert alice_sum.status_code == 200
    a_body = alice_sum.json()
    assert a_body["scope"] == "user"
    assert a_body["sessions"]["total_sessions"] == 1
    assert a_body["sessions"]["by_status"]["COMPLETED"] == 1
    assert a_body["permissions"]["total_events"] == 2
    assert a_body["security"] is None

    # Alice cannot request Bob's report or global security report
    assert (
        client.get(
            f"/api/v1/reports/summary?user_id={bob['id']}", headers=alice_headers
        ).status_code
        == 403
    )
    assert client.get("/api/v1/reports/security", headers=alice_headers).status_code == 403

    # Invalid date range -> 422
    now = datetime.now(timezone.utc)
    bad_range = client.get(
        f"/api/v1/reports/sessions?date_from={(now + timedelta(days=1)).isoformat()}&date_to={now.isoformat()}",
        headers=alice_headers,
    )
    assert bad_range.status_code == 422

    # Admin global summary & security report
    admin_sum = client.get("/api/v1/reports/summary", headers=admin_headers)
    assert admin_sum.status_code == 200
    adm_body = admin_sum.json()
    assert adm_body["scope"] == "admin"
    assert adm_body["sessions"]["total_sessions"] == 2
    assert adm_body["security"]["total_security_events"] == 1
    assert adm_body["security"]["open_security_events"] == 1

    # Admin filtered to Alice specifically
    admin_alice = client.get(
        f"/api/v1/reports/sessions?user_id={alice['id']}", headers=admin_headers
    )
    assert admin_alice.status_code == 200
    assert admin_alice.json()["summary"]["total_sessions"] == 1
    assert admin_alice.json()["summary"]["average_duration_seconds"] is not None

    sec_rep = client.get("/api/v1/reports/security", headers=admin_headers)
    assert sec_rep.status_code == 200
    assert sec_rep.json()["security"]["by_severity"]["medium"] == 1
    assert sec_rep.json()["security"]["total_audit_events"] >= 1

