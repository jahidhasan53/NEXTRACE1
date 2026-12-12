import uuid
from collections.abc import Generator
from concurrent.futures import ThreadPoolExecutor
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
from app.models import AuditLog, Role, TestingSession as TestingSessionModel, User, UserRole

STRONG_PW = "Strong!Pass#2026"


def _make_sqlite_engine(db_path: Path):
    engine = create_engine(
        f"sqlite:///{db_path}",
        connect_args={"check_same_thread": False, "timeout": 15},
    )

    @event.listens_for(engine, "connect")
    def _enable_sqlite_fk(dbapi_connection, _connection_record) -> None:
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    return engine


@pytest.fixture
def sessions_env(
    tmp_path: Path,
) -> Generator[tuple[FastAPI, TestClient, sessionmaker, Settings], None, None]:
    """Isolated SQLite app environment with seeded RBAC roles for Phase 6 tests."""
    db_path = tmp_path / "phase6_sessions.db"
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
        SECRET_KEY="phase6_test_secret_key_with_sufficient_entropy_32chars",
        CORS_ORIGINS="http://localhost:5173",
        RATE_LIMIT_DEFAULT_PER_MINUTE=500,
        RATE_LIMIT_LOGIN_PER_MINUTE=20,
        MAX_ACTIVE_SESSIONS_PER_USER=2,
        DEFAULT_SESSION_DURATION_MINUTES=30,
        MAX_SESSION_DURATION_MINUTES=120,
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
        json={
            "username": username,
            "email": email,
            "password": STRONG_PW,
            "full_name": username,
        },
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


def test_session_creation_ownership_and_client_user_id_rejection(sessions_env) -> None:
    """Session creation binds owner from JWT and rejects client-supplied user_id or missing consent."""
    _app, client, _sf, _cfg = sessions_env
    alice = _register(client, username="alice_s", email="alice@example.com")
    bob = _register(client, username="bob_s", email="bob@example.com")
    alice_headers = _login_headers(client, "alice@example.com")

    # Unauthenticated -> 401
    assert (
        client.post("/api/v1/sessions/", json={"name": "Unauthorized"}).status_code == 401
    )

    # Supplying client user_id is rejected (extra="forbid")
    forged = client.post(
        "/api/v1/sessions/",
        headers=alice_headers,
        json={"name": "Forged Owner", "user_id": bob["id"]},
    )
    assert forged.status_code == 422

    # Missing explicit consent confirmation is rejected
    no_consent = client.post(
        "/api/v1/sessions/",
        headers=alice_headers,
        json={"name": "No Consent", "consent_confirmed": False},
    )
    assert no_consent.status_code == 422

    # Duration above MAX_SESSION_DURATION_MINUTES is rejected
    too_long = client.post(
        "/api/v1/sessions/",
        headers=alice_headers,
        json={"name": "Too Long", "duration_minutes": 180},
    )
    assert too_long.status_code == 422

    created = client.post(
        "/api/v1/sessions/",
        headers=alice_headers,
        json={
            "name": "Camera Consent Audit",
            "description": "Verify browser prompt behavior",
            "session_type": "camera_permission",
        },
    )
    assert created.status_code == 201
    body = created.json()
    assert body["user_id"] == alice["id"]
    assert body["status"] == "CREATED"
    assert body["started_at"] is None
    assert body["ended_at"] is None
    assert body["expires_at"] is not None
    assert body["duration_minutes"] == 30


def test_session_lifecycle_and_invalid_state_transitions(sessions_env) -> None:
    """Enforce CREATED -> ACTIVE -> COMPLETED/CANCELLED and block invalid transitions."""
    _app, client, session_factory, _cfg = sessions_env
    _register(client, username="alice_s", email="alice@example.com")
    headers = _login_headers(client, "alice@example.com")

    created = client.post(
        "/api/v1/sessions/",
        headers=headers,
        json={"name": "Lifecycle Test", "session_type": "consent_check"},
    ).json()
    sid = created["id"]

    # Cannot end a session that was never started
    end_early = client.post(f"/api/v1/sessions/{sid}/end", headers=headers)
    assert end_early.status_code == 409

    # Cannot complete via PATCH when not started
    patch_complete = client.patch(
        f"/api/v1/sessions/{sid}", headers=headers, json={"status": "COMPLETED"}
    )
    assert patch_complete.status_code == 409

    # Unauthorized status value rejected
    bad_status = client.patch(
        f"/api/v1/sessions/{sid}", headers=headers, json={"status": "EXPIRED"}
    )
    assert bad_status.status_code == 422

    # Start CREATED -> ACTIVE
    started = client.post(f"/api/v1/sessions/{sid}/start", headers=headers)
    assert started.status_code == 200
    assert started.json()["status"] == "ACTIVE"
    assert started.json()["started_at"] is not None

    # End ACTIVE -> COMPLETED
    ended = client.post(f"/api/v1/sessions/{sid}/end", headers=headers)
    assert ended.status_code == 200
    assert ended.json()["status"] == "COMPLETED"
    assert ended.json()["ended_at"] is not None

    # Cannot restart COMPLETED session
    assert client.post(f"/api/v1/sessions/{sid}/start", headers=headers).status_code == 409
    assert (
        client.patch(
            f"/api/v1/sessions/{sid}", headers=headers, json={"name": "Mutated"}
        ).status_code
        == 409
    )

    # Create and cancel a second session, then verify it cannot be started
    s2 = client.post(
        "/api/v1/sessions/",
        headers=headers,
        json={"name": "Cancelled Session"},
    ).json()
    cancelled = client.patch(
        f"/api/v1/sessions/{s2['id']}",
        headers=headers,
        json={"status": "CANCELLED"},
    )
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "CANCELLED"
    assert client.post(f"/api/v1/sessions/{s2['id']}/start", headers=headers).status_code == 409

    with session_factory() as db:
        events = {
            log.event_type
            for log in db.scalars(select(AuditLog)).all()
            if log.event_type.startswith("session.")
        }
        assert {
            "session.created",
            "session.started",
            "session.completed",
            "session.cancelled",
        }.issubset(events)


def test_active_session_limit_and_concurrent_creation(sessions_env) -> None:
    """Concurrent auto_start session creations cannot bypass MAX_ACTIVE_SESSIONS_PER_USER=2."""
    app, client, session_factory, _cfg = sessions_env
    _register(client, username="alice_s", email="alice@example.com")
    headers = _login_headers(client, "alice@example.com")

    def _create_auto_start(idx: int) -> int:
        with TestClient(app) as local_client:
            resp = local_client.post(
                "/api/v1/sessions/",
                headers=headers,
                json={"name": f"Concurrent Session {idx}", "auto_start": True},
            )
            return resp.status_code

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(_create_auto_start, range(4)))

    assert results.count(201) == 2
    assert results.count(409) == 2

    with session_factory() as db:
        active = db.scalars(
            select(TestingSessionModel).where(TestingSessionModel.status == "ACTIVE")
        ).all()
        assert len(active) == 2


def test_session_expiration_and_admin_cleanup(sessions_env) -> None:
    """Overdue sessions transition to EXPIRED automatically and via admin cleanup."""
    _app, client, session_factory, _cfg = sessions_env
    _register(client, username="admin_s", email="admin@example.com")
    _promote_to_admin(session_factory, "admin@example.com")
    _register(client, username="alice_s", email="alice@example.com")

    alice_headers = _login_headers(client, "alice@example.com")
    admin_headers = _login_headers(client, "admin@example.com")

    s1 = client.post(
        "/api/v1/sessions/",
        headers=alice_headers,
        json={"name": "Expiring Soon", "auto_start": True},
    ).json()
    s2 = client.post(
        "/api/v1/sessions/",
        headers=alice_headers,
        json={"name": "Expiring Batch"},
    ).json()

    # Backdate expires_at in DB to simulate elapsed expiration time
    past = datetime.now(timezone.utc) - timedelta(minutes=5)
    with session_factory() as db:
        for sid in (s1["id"], s2["id"]):
            obj = db.scalar(
                select(TestingSessionModel).where(TestingSessionModel.id == uuid.UUID(sid))
            )
            assert obj is not None
            obj.expires_at = past
        db.commit()

    # Non-admin cannot invoke cleanup-expired
    assert (
        client.post("/api/v1/sessions/cleanup-expired", headers=alice_headers).status_code
        == 403
    )

    # Reading s1 triggers lazy expiration
    s1_get = client.get(f"/api/v1/sessions/{s1['id']}", headers=alice_headers)
    assert s1_get.status_code == 200
    assert s1_get.json()["status"] == "EXPIRED"

    # Admin cleanup expires remaining s2
    cleanup = client.post("/api/v1/sessions/cleanup-expired", headers=admin_headers)
    assert cleanup.status_code == 200
    assert cleanup.json()["expired_count"] == 1

    # Expired session cannot be started
    assert client.post(f"/api/v1/sessions/{s2['id']}/start", headers=alice_headers).status_code == 409


def test_idor_prevention_and_admin_purpose_authorization(sessions_env) -> None:
    """Users cannot access other users' sessions; admins need explicit admin_purpose for cross-user reads."""
    _app, client, session_factory, _cfg = sessions_env
    _register(client, username="admin_s", email="admin@example.com")
    _promote_to_admin(session_factory, "admin@example.com")
    alice = _register(client, username="alice_s", email="alice@example.com")
    _register(client, username="bob_s", email="bob@example.com")

    alice_headers = _login_headers(client, "alice@example.com")
    bob_headers = _login_headers(client, "bob@example.com")
    admin_headers = _login_headers(client, "admin@example.com")

    alice_sess = client.post(
        "/api/v1/sessions/",
        headers=alice_headers,
        json={"name": "Alice Private Session"},
    ).json()
    sid = alice_sess["id"]

    # Bob IDOR attempts -> 403
    assert client.get(f"/api/v1/sessions/{sid}", headers=bob_headers).status_code == 403
    assert (
        client.patch(
            f"/api/v1/sessions/{sid}", headers=bob_headers, json={"name": "Hacked"}
        ).status_code
        == 403
    )
    assert client.post(f"/api/v1/sessions/{sid}/start", headers=bob_headers).status_code == 403
    assert client.post(f"/api/v1/sessions/{sid}/end", headers=bob_headers).status_code == 403
    assert client.delete(f"/api/v1/sessions/{sid}", headers=bob_headers).status_code == 403
    assert (
        client.get(
            f"/api/v1/sessions/?include_all=true&user_id={alice['id']}&admin_purpose=audit",
            headers=bob_headers,
        ).status_code
        == 403
    )

    # Admin without admin_purpose -> 403
    assert client.get(f"/api/v1/sessions/{sid}", headers=admin_headers).status_code == 403
    assert (
        client.get("/api/v1/sessions/?include_all=true", headers=admin_headers).status_code
        == 403
    )

    # Admin WITH explicit admin_purpose -> 200 and audited
    admin_read = client.get(
        f"/api/v1/sessions/{sid}?admin_purpose=Compliance+audit+review",
        headers=admin_headers,
    )
    assert admin_read.status_code == 200
    assert admin_read.json()["id"] == sid

    # Even admin cannot start/end another user's consent session
    assert client.post(f"/api/v1/sessions/{sid}/start", headers=admin_headers).status_code == 403

    with session_factory() as db:
        admin_logs = db.scalars(
            select(AuditLog).where(AuditLog.event_type == "session.admin_accessed")
        ).all()
        assert len(admin_logs) == 1


def test_session_history_pagination_filtering_search_and_deletion(sessions_env) -> None:
    """Verify history search, filtering, pagination, max page size, and soft deletion."""
    _app, client, session_factory, _cfg = sessions_env
    _register(client, username="alice_s", email="alice@example.com")
    headers = _login_headers(client, "alice@example.com")

    s1 = client.post(
        "/api/v1/sessions/",
        headers=headers,
        json={"name": "Alpha Camera Test", "session_type": "camera_permission"},
    ).json()
    s2 = client.post(
        "/api/v1/sessions/",
        headers=headers,
        json={
            "name": "Beta Location Test",
            "session_type": "location_permission",
            "auto_start": True,
        },
    ).json()
    s3 = client.post(
        "/api/v1/sessions/",
        headers=headers,
        json={"name": "Gamma Combined Check", "session_type": "combined"},
    ).json()

    # Max page_size > 100 -> 422
    assert client.get("/api/v1/sessions/?page_size=101", headers=headers).status_code == 422

    # Filter by status=ACTIVE
    active_list = client.get("/api/v1/sessions/?status=ACTIVE", headers=headers)
    assert active_list.status_code == 200
    assert active_list.json()["total"] == 1
    assert active_list.json()["items"][0]["id"] == s2["id"]

    # Filter by session_type
    cam_list = client.get(
        "/api/v1/sessions/?session_type=camera_permission", headers=headers
    )
    assert cam_list.status_code == 200
    assert cam_list.json()["total"] == 1
    assert cam_list.json()["items"][0]["id"] == s1["id"]

    # Search literal wildcard protection
    assert (
        client.get("/api/v1/sessions/?search=%25", headers=headers).json()["total"] == 0
    )
    search_gamma = client.get("/api/v1/sessions/?search=Gamma", headers=headers)
    assert search_gamma.status_code == 200
    assert search_gamma.json()["total"] == 1
    assert search_gamma.json()["items"][0]["id"] == s3["id"]

    # Pagination
    paged = client.get(
        "/api/v1/sessions/?page=1&page_size=2&sort_by=created_at&sort_order=asc",
        headers=headers,
    )
    assert paged.status_code == 200
    assert paged.json()["total"] == 3
    assert len(paged.json()["items"]) == 2
    assert paged.json()["total_pages"] == 2

    # Delete s2 -> excluded from list & get, but audit log preserved
    del_res = client.delete(f"/api/v1/sessions/{s2['id']}", headers=headers)
    assert del_res.status_code == 200
    assert client.get(f"/api/v1/sessions/{s2['id']}", headers=headers).status_code == 404
    assert client.get("/api/v1/sessions/", headers=headers).json()["total"] == 2

    with session_factory() as db:
        deleted_logs = db.scalars(
            select(AuditLog).where(AuditLog.event_type == "session.deleted")
        ).all()
        assert len(deleted_logs) == 1

