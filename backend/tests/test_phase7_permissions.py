import uuid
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
from app.models import AuditLog, PermissionEvent, Role, TestingSession as TestingSessionModel, User, UserRole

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
def perm_env(
    tmp_path: Path,
) -> Generator[tuple[FastAPI, TestClient, sessionmaker, Settings], None, None]:
    """Isolated SQLite app environment with seeded RBAC roles for Phase 7 tests."""
    db_path = tmp_path / "phase7_permissions.db"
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
        SECRET_KEY="phase7_test_secret_key_with_sufficient_entropy_32chars",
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


def _create_active_session(
    client: TestClient,
    headers: dict[str, str],
    *,
    name: str = "Combined Permission Test",
    session_type: str = "combined",
    auto_start: bool = True,
) -> dict:
    res = client.post(
        "/api/v1/sessions/",
        headers=headers,
        json={
            "name": name,
            "session_type": session_type,
            "consent_confirmed": True,
            "auto_start": auto_start,
        },
    )
    assert res.status_code == 201, res.text
    return res.json()


def _promote_to_admin(session_factory: sessionmaker, email: str) -> None:
    with session_factory() as db:
        user = db.scalar(select(User).where(User.email == email))
        admin_role = db.scalar(select(Role).where(Role.name == RoleName.ADMIN.value))
        assert user is not None and admin_role is not None
        db.add(UserRole(user_id=user.id, role_id=admin_role.id))
        db.commit()


def test_camera_and_gps_permission_event_workflows(perm_env) -> None:
    """Record explicit CAMERA and GPS events, stop camera, clear GPS metadata, and verify audits."""
    _app, client, session_factory, _cfg = perm_env
    alice = _register(client, username="alice_p", email="alice@example.com")
    headers = _login_headers(client, "alice@example.com")
    session = _create_active_session(client, headers)
    sid = session["id"]

    # Camera requested -> granted -> stopped
    req_cam = client.post(
        f"/api/v1/sessions/{sid}/permission-events",
        headers=headers,
        json={
            "permission_type": "CAMERA",
            "event_type": "REQUESTED",
            "consent_given": True,
            "user_initiated": True,
            "client_event_id": "cam-req-0001",
            "event_metadata": {"browser_api": "MediaDevices", "permission_state": "prompt"},
        },
    )
    assert req_cam.status_code == 201
    assert req_cam.json()["user_id"] == alice["id"]
    assert req_cam.json()["permission_status"] == "PROMPT"

    grant_cam = client.post(
        "/api/v1/camera/permission-event",
        headers=headers,
        json={
            "session_id": sid,
            "event_type": "GRANTED",
            "consent_given": True,
            "user_initiated": True,
            "client_event_id": "cam-grant-0002",
            "event_metadata": {"device_count": 1, "facing_mode": "user"},
        },
    )
    assert grant_cam.status_code == 201

    stop_cam = client.post(
        "/api/v1/camera/stop",
        headers=headers,
        json={"session_id": sid, "client_event_id": "cam-stop-0003"},
    )
    assert stop_cam.status_code == 200
    assert stop_cam.json()["event_type"] == "STOPPED"

    cam_status = client.get(f"/api/v1/camera/status?session_id={sid}", headers=headers)
    assert cam_status.status_code == 200
    assert cam_status.json()["latest_event_type"] == "STOPPED"

    # GPS granted -> timeout -> clear
    gps_grant = client.post(
        "/api/v1/location/permission-event",
        headers=headers,
        json={
            "session_id": sid,
            "event_type": "GRANTED",
            "consent_given": True,
            "user_initiated": True,
            "client_event_id": "gps-grant-0004",
            "event_metadata": {
                "browser_api": "Geolocation",
                "high_accuracy_requested": False,
                "coordinate_storage_policy": "omitted_by_default",
            },
        },
    )
    assert gps_grant.status_code == 201

    clear_gps = client.post(
        "/api/v1/location/clear",
        headers=headers,
        json={"session_id": sid, "client_event_id": "gps-clear-0005"},
    )
    assert clear_gps.status_code == 200
    assert clear_gps.json()["cleared_events"] == 1

    gps_status = client.get(f"/api/v1/location/status?session_id={sid}", headers=headers)
    assert gps_status.status_code == 200
    assert gps_status.json()["latest_event_type"] == "CLEARED"

    with session_factory() as db:
        gps_rows = db.scalars(
            select(PermissionEvent).where(PermissionEvent.permission_type == "GPS")
        ).all()
        assert len(gps_rows) == 2
        assert all(row.cleared_at is not None for row in gps_rows)

        audit_types = {
            log.event_type
            for log in db.scalars(select(AuditLog)).all()
            if log.event_type.startswith("permission.")
        }
        assert {
            "permission.camera_event",
            "permission.gps_event",
            "permission.location_cleared",
        }.issubset(audit_types)


def test_missing_auth_and_session_ownership_idor_prevention(perm_env) -> None:
    """Unauthenticated callers get 401; non-owners (including admins) cannot record events."""
    _app, client, session_factory, _cfg = perm_env
    _register(client, username="admin_p", email="admin@example.com")
    _promote_to_admin(session_factory, "admin@example.com")
    _register(client, username="alice_p", email="alice@example.com")
    _register(client, username="bob_p", email="bob@example.com")

    alice_headers = _login_headers(client, "alice@example.com")
    bob_headers = _login_headers(client, "bob@example.com")
    admin_headers = _login_headers(client, "admin@example.com")

    sid = _create_active_session(client, alice_headers)["id"]

    # Unauthenticated
    assert (
        client.post(
            f"/api/v1/sessions/{sid}/permission-events",
            json={
                "permission_type": "CAMERA",
                "event_type": "REQUESTED",
                "consent_given": True,
            },
        ).status_code
        == 401
    )
    assert (
        client.get(f"/api/v1/sessions/{sid}/permission-events").status_code == 401
    )

    # Bob IDOR attempts
    assert (
        client.post(
            f"/api/v1/sessions/{sid}/permission-events",
            headers=bob_headers,
            json={
                "permission_type": "CAMERA",
                "event_type": "GRANTED",
                "consent_given": True,
            },
        ).status_code
        == 403
    )
    assert (
        client.get(
            f"/api/v1/sessions/{sid}/permission-events", headers=bob_headers
        ).status_code
        == 403
    )
    assert (
        client.post(
            "/api/v1/location/clear", headers=bob_headers, json={"session_id": sid}
        ).status_code
        == 403
    )

    # Even ADMIN cannot forge consent events into Alice's session
    assert (
        client.post(
            f"/api/v1/sessions/{sid}/permission-events",
            headers=admin_headers,
            json={
                "permission_type": "GPS",
                "event_type": "GRANTED",
                "consent_given": True,
            },
        ).status_code
        == 403
    )

    # ADMIN can view history ONLY with explicit admin_purpose
    assert (
        client.get(
            f"/api/v1/sessions/{sid}/permission-events", headers=admin_headers
        ).status_code
        == 403
    )
    admin_view = client.get(
        f"/api/v1/sessions/{sid}/permission-events?admin_purpose=Security+compliance+audit",
        headers=admin_headers,
    )
    assert admin_view.status_code == 200


def test_privacy_restrictions_consent_and_client_user_id_rejection(perm_env) -> None:
    """Reject raw camera media, exact GPS coords, missing consent, non-user initiation, and client user_id."""
    _app, client, _sf, _cfg = perm_env
    _register(client, username="alice_p", email="alice@example.com")
    bob = _register(client, username="bob_p", email="bob@example.com")
    headers = _login_headers(client, "alice@example.com")
    sid = _create_active_session(client, headers)["id"]

    # Client-supplied user_id rejected (extra="forbid")
    assert (
        client.post(
            f"/api/v1/sessions/{sid}/permission-events",
            headers=headers,
            json={
                "user_id": bob["id"],
                "permission_type": "CAMERA",
                "event_type": "GRANTED",
                "consent_given": True,
            },
        ).status_code
        == 422
    )

    # consent_given=False rejected
    assert (
        client.post(
            f"/api/v1/sessions/{sid}/permission-events",
            headers=headers,
            json={
                "permission_type": "CAMERA",
                "event_type": "GRANTED",
                "consent_given": False,
                "user_initiated": True,
            },
        ).status_code
        == 422
    )

    # user_initiated=False rejected
    assert (
        client.post(
            f"/api/v1/sessions/{sid}/permission-events",
            headers=headers,
            json={
                "permission_type": "GPS",
                "event_type": "GRANTED",
                "consent_given": True,
                "user_initiated": False,
            },
        ).status_code
        == 422
    )

    # Precise GPS coordinates rejected
    for forbidden_meta in (
        {"latitude": 23.8103, "longitude": 90.4125},
        {"coords": "23.81,90.41"},
        {"accuracy": 5.2},
        {"image_data": "abc"},
        {"reason": "data:image/png;base64,iVBORw0KGgo="},
        {"unexpected_key": "value"},
    ):
        res = client.post(
            f"/api/v1/sessions/{sid}/permission-events",
            headers=headers,
            json={
                "permission_type": "GPS",
                "event_type": "GRANTED",
                "consent_given": True,
                "event_metadata": forbidden_meta,
            },
        )
        assert res.status_code == 422


def test_invalid_types_states_scope_and_duplicate_event_protection(perm_env) -> None:
    """Reject invalid enums, non-ACTIVE/expired sessions, scope mismatch, and duplicate client_event_id."""
    _app, client, session_factory, _cfg = perm_env
    _register(client, username="alice_p", email="alice@example.com")
    headers = _login_headers(client, "alice@example.com")

    # CREATED (unstarted) session -> 409
    created_sess = _create_active_session(
        client, headers, name="Unstarted", auto_start=False
    )
    assert (
        client.post(
            f"/api/v1/sessions/{created_sess['id']}/permission-events",
            headers=headers,
            json={
                "permission_type": "CAMERA",
                "event_type": "REQUESTED",
                "consent_given": True,
            },
        ).status_code
        == 409
    )

    # COMPLETED session -> 409
    cam_sess = _create_active_session(
        client, headers, name="Camera Only", session_type="camera_permission"
    )
    cam_sid = cam_sess["id"]

    # Scope mismatch (GPS event in camera_permission session) -> 422
    assert (
        client.post(
            f"/api/v1/sessions/{cam_sid}/permission-events",
            headers=headers,
            json={
                "permission_type": "GPS",
                "event_type": "GRANTED",
                "consent_given": True,
            },
        ).status_code
        == 422
    )

    # Invalid permission_type / event_type -> 422
    assert (
        client.post(
            f"/api/v1/sessions/{cam_sid}/permission-events",
            headers=headers,
            json={
                "permission_type": "MICROPHONE",
                "event_type": "GRANTED",
                "consent_given": True,
            },
        ).status_code
        == 422
    )
    assert (
        client.post(
            f"/api/v1/sessions/{cam_sid}/permission-events",
            headers=headers,
            json={
                "permission_type": "CAMERA",
                "event_type": "SILENT_CAPTURE",
                "consent_given": True,
            },
        ).status_code
        == 422
    )

    # Duplicate client_event_id -> 409
    first = client.post(
        f"/api/v1/sessions/{cam_sid}/permission-events",
        headers=headers,
        json={
            "permission_type": "CAMERA",
            "event_type": "GRANTED",
            "consent_given": True,
            "client_event_id": "unique-evt-001",
        },
    )
    assert first.status_code == 201
    dup = client.post(
        f"/api/v1/sessions/{cam_sid}/permission-events",
        headers=headers,
        json={
            "permission_type": "CAMERA",
            "event_type": "GRANTED",
            "consent_given": True,
            "client_event_id": "unique-evt-001",
        },
    )
    assert dup.status_code == 409

    # End session -> COMPLETED rejects further events
    assert client.post(f"/api/v1/sessions/{cam_sid}/end", headers=headers).status_code == 200
    assert (
        client.post(
            f"/api/v1/sessions/{cam_sid}/permission-events",
            headers=headers,
            json={
                "permission_type": "CAMERA",
                "event_type": "STOPPED",
                "consent_given": True,
            },
        ).status_code
        == 409
    )

    # Expired session transitions and rejects new events
    exp_sess = _create_active_session(client, headers, name="Expiring")
    with session_factory() as db:
        obj = db.scalar(
            select(TestingSessionModel).where(
                TestingSessionModel.id == uuid.UUID(exp_sess["id"])
            )
        )
        assert obj is not None
        obj.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
        db.commit()

    exp_attempt = client.post(
        f"/api/v1/sessions/{exp_sess['id']}/permission-events",
        headers=headers,
        json={
            "permission_type": "CAMERA",
            "event_type": "REQUESTED",
            "consent_given": True,
        },
    )
    assert exp_attempt.status_code == 409


def test_permission_event_history_pagination_and_filtering(perm_env) -> None:
    """Verify paginated event history and filtering by permission_type and event_type."""
    _app, client, _sf, _cfg = perm_env
    _register(client, username="alice_p", email="alice@example.com")
    headers = _login_headers(client, "alice@example.com")
    sid = _create_active_session(client, headers)["id"]

    events_to_post = [
        ("CAMERA", "REQUESTED"),
        ("CAMERA", "DENIED"),
        ("GPS", "REQUESTED"),
        ("GPS", "TIMEOUT"),
        ("GPS", "GRANTED"),
    ]
    for idx, (ptype, etype) in enumerate(events_to_post):
        res = client.post(
            f"/api/v1/sessions/{sid}/permission-events",
            headers=headers,
            json={
                "permission_type": ptype,
                "event_type": etype,
                "consent_given": True,
                "client_event_id": f"hist-evt-{idx:04d}",
            },
        )
        assert res.status_code == 201

    page1 = client.get(
        f"/api/v1/sessions/{sid}/permission-events?page=1&page_size=2",
        headers=headers,
    )
    assert page1.status_code == 200
    assert page1.json()["total"] == 5
    assert len(page1.json()["items"]) == 2
    assert page1.json()["total_pages"] == 3

    gps_only = client.get(
        f"/api/v1/sessions/{sid}/permission-events?permission_type=GPS",
        headers=headers,
    )
    assert gps_only.status_code == 200
    assert gps_only.json()["total"] == 3

    timeout_only = client.get(
        f"/api/v1/sessions/{sid}/permission-events?event_type=TIMEOUT",
        headers=headers,
    )
    assert timeout_only.status_code == 200
    assert timeout_only.json()["total"] == 1
    assert timeout_only.json()["items"][0]["event_type"] == "TIMEOUT"
