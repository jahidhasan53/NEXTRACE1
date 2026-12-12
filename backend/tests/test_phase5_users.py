import uuid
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
from app.models import AuditLog, RefreshSession, Role, User, UserRole
from app.services.user_service import UserService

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
def users_env(
    tmp_path: Path,
) -> Generator[tuple[FastAPI, TestClient, sessionmaker, Settings], None, None]:
    """Isolated SQLite app environment with seeded RBAC roles for Phase 5 tests."""
    db_path = tmp_path / "phase5_users.db"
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
        SECRET_KEY="phase5_test_secret_key_with_sufficient_entropy_32chars",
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


def _register(
    client: TestClient,
    *,
    username: str,
    email: str,
    full_name: str | None = None,
) -> dict:
    res = client.post(
        "/api/v1/auth/register",
        json={
            "username": username,
            "email": email,
            "password": STRONG_PW,
            "full_name": full_name,
        },
    )
    assert res.status_code == 201, res.text
    return res.json()


def _login_headers(client: TestClient, identifier: str) -> tuple[dict[str, str], dict]:
    res = client.post(
        "/api/v1/auth/login",
        json={"identifier": identifier, "password": STRONG_PW},
    )
    assert res.status_code == 200, res.text
    data = res.json()
    return {"Authorization": f"Bearer {data['access_token']}"}, data


def _promote_to_admin(session_factory: sessionmaker, email: str) -> None:
    with session_factory() as db:
        user = db.scalar(select(User).where(User.email == email))
        admin_role = db.scalar(select(Role).where(Role.name == RoleName.ADMIN.value))
        assert user is not None and admin_role is not None
        db.add(UserRole(user_id=user.id, role_id=admin_role.id))
        db.commit()


def test_self_profile_retrieval_update_and_mass_assignment_prevention(users_env) -> None:
    """Users can view/update permitted profile fields but cannot escalate privileges or status."""
    _app, client, session_factory, _cfg = users_env
    _register(client, username="alice_u", email="alice@example.com", full_name="Alice Old")
    _register(client, username="bob_u", email="bob@example.com")
    headers, _ = _login_headers(client, "alice@example.com")

    # Unauthenticated -> 401
    assert client.get("/api/v1/users/me").status_code == 401

    me = client.get("/api/v1/users/me", headers=headers)
    assert me.status_code == 200
    body = me.json()
    assert body["username"] == "alice_u"
    assert body["full_name"] == "Alice Old"
    assert "password_hash" not in body
    assert "token_version" not in body

    # Valid update
    upd = client.patch(
        "/api/v1/users/me",
        headers=headers,
        json={"full_name": "Alice Updated", "username": "alice_new"},
    )
    assert upd.status_code == 200
    assert upd.json()["full_name"] == "Alice Updated"
    assert upd.json()["username"] == "alice_new"

    # Duplicate username rejected
    dup = client.patch(
        "/api/v1/users/me",
        headers=headers,
        json={"username": "bob_u"},
    )
    assert dup.status_code == 409

    # Mass assignment attempts rejected with 422
    for forbidden_payload in (
        {"roles": ["ADMIN"]},
        {"status": "suspended"},
        {"is_verified": True},
        {"token_version": 99},
    ):
        assert (
            client.patch("/api/v1/users/me", headers=headers, json=forbidden_payload).status_code
            == 422
        )

    with session_factory() as db:
        audit = db.scalars(
            select(AuditLog).where(AuditLog.event_type == "user.profile_updated")
        ).all()
        assert len(audit) == 1


def test_verified_email_change_workflow_and_uniqueness(users_env) -> None:
    """Email change requires current password, enforces uniqueness, and verifies token."""
    _app, client, session_factory, cfg = users_env
    _register(client, username="alice_u", email="alice@example.com")
    _register(client, username="bob_u", email="bob@example.com")
    headers, _ = _login_headers(client, "alice@example.com")

    # Wrong current password -> 401
    bad_pw = client.post(
        "/api/v1/users/me/change-email",
        headers=headers,
        json={"new_email": "alice_new@example.com", "current_password": "Wrong!Pass#999"},
    )
    assert bad_pw.status_code == 401

    # Already registered email -> 409
    dup_email = client.post(
        "/api/v1/users/me/change-email",
        headers=headers,
        json={"new_email": "bob@example.com", "current_password": STRONG_PW},
    )
    assert dup_email.status_code == 409

    # HTTP endpoint prepares verification without exposing raw token
    req_ok = client.post(
        "/api/v1/users/me/change-email",
        headers=headers,
        json={"new_email": "alice_new@example.com", "current_password": STRONG_PW},
    )
    assert req_ok.status_code == 200
    assert "token" not in req_ok.json()["message"].lower() or "verification" in req_ok.json()["message"].lower()

    # Simulate email delivery via service token and confirm
    with session_factory() as db:
        user = db.scalar(select(User).where(User.email == "alice@example.com"))
        assert user is not None
        from app.schemas.user import ChangeEmailRequest

        _, raw_token = UserService().request_email_change(
            db,
            user=user,
            payload=ChangeEmailRequest(
                new_email="alice_verified@example.com",
                current_password=STRONG_PW,
            ),
            cfg=cfg,
            ip_address="127.0.0.1",
            user_agent="pytest",
            request_id="req-email",
        )

    confirm_ok = client.post(
        "/api/v1/users/me/change-email/confirm",
        headers=headers,
        json={"token": raw_token},
    )
    assert confirm_ok.status_code == 200
    assert confirm_ok.json()["email"] == "alice_verified@example.com"
    assert confirm_ok.json()["is_verified"] is True

    # Reusing the same token fails
    reuse_tok = client.post(
        "/api/v1/users/me/change-email/confirm",
        headers=headers,
        json={"token": raw_token},
    )
    assert reuse_tok.status_code == 400


def test_non_admin_blocked_from_admin_and_idor_endpoints(users_env) -> None:
    """Ordinary users cannot list, inspect, modify, or assign roles on any user accounts."""
    _app, client, _sf, _cfg = users_env
    _register(client, username="alice_u", email="alice@example.com")
    bob = _register(client, username="bob_u", email="bob@example.com")
    headers, _ = _login_headers(client, "alice@example.com")

    assert client.get("/api/v1/users/", headers=headers).status_code == 403
    assert client.get("/api/v1/users/roles", headers=headers).status_code == 403
    assert client.get(f"/api/v1/users/{bob['id']}", headers=headers).status_code == 403
    assert (
        client.patch(
            f"/api/v1/users/{bob['id']}",
            headers=headers,
            json={"status": "suspended"},
        ).status_code
        == 403
    )
    assert (
        client.post(f"/api/v1/users/{bob['id']}/activate", headers=headers).status_code == 403
    )
    assert (
        client.post(f"/api/v1/users/{bob['id']}/deactivate", headers=headers).status_code == 403
    )
    assert (
        client.post(f"/api/v1/users/{bob['id']}/revoke-sessions", headers=headers).status_code
        == 403
    )
    assert (
        client.post(
            f"/api/v1/users/{bob['id']}/roles",
            headers=headers,
            json={"role_name": "ADMIN"},
        ).status_code
        == 403
    )


def test_admin_search_pagination_filtering_and_sorting(users_env) -> None:
    """Admin listing supports search, role/status filtering, sorting, and max page size."""
    _app, client, session_factory, _cfg = users_env
    _register(client, username="admin_one", email="admin1@example.com")
    _promote_to_admin(session_factory, "admin1@example.com")
    _register(client, username="charlie_sec", email="charlie@example.com")
    dana = _register(client, username="dana_sec", email="dana@example.com")

    admin_headers, _ = _login_headers(client, "admin1@example.com")

    # Mark dana as pending_verification
    upd = client.patch(
        f"/api/v1/users/{dana['id']}",
        headers=admin_headers,
        json={"status": "pending_verification"},
    )
    assert upd.status_code == 200
    assert upd.json()["status"] == "pending_verification"
    assert upd.json()["is_active"] is False

    # Max page_size > 100 rejected
    assert (
        client.get("/api/v1/users/?page_size=101", headers=admin_headers).status_code == 422
    )

    # Filter by role=ADMIN
    admins = client.get("/api/v1/users/?role=ADMIN", headers=admin_headers)
    assert admins.status_code == 200
    assert admins.json()["total"] == 1
    assert admins.json()["items"][0]["username"] == "admin_one"

    # Filter by status=pending_verification
    pending = client.get(
        "/api/v1/users/?status=pending_verification", headers=admin_headers
    )
    assert pending.status_code == 200
    assert pending.json()["total"] == 1
    assert pending.json()["items"][0]["username"] == "dana_sec"

    # Search with SQL LIKE wildcard literal safety (% should not match all users)
    wildcard = client.get("/api/v1/users/?search=%25", headers=admin_headers)
    assert wildcard.status_code == 200
    assert wildcard.json()["total"] == 0

    # Pagination
    paged = client.get(
        "/api/v1/users/?page=1&page_size=2&sort_order=asc", headers=admin_headers
    )
    assert paged.status_code == 200
    assert paged.json()["total"] == 3
    assert len(paged.json()["items"]) == 2
    assert paged.json()["total_pages"] == 2


def test_account_activation_deactivation_status_and_session_revocation(users_env) -> None:
    """Deactivating or suspending an account revokes sessions and blocks access immediately."""
    _app, client, session_factory, _cfg = users_env
    _register(client, username="admin_one", email="admin1@example.com")
    _promote_to_admin(session_factory, "admin1@example.com")
    target = _register(client, username="target_u", email="target@example.com")

    admin_headers, _ = _login_headers(client, "admin1@example.com")
    target_headers, _ = _login_headers(client, "target@example.com")

    # Deactivate target user
    deact = client.post(
        f"/api/v1/users/{target['id']}/deactivate", headers=admin_headers
    )
    assert deact.status_code == 200
    assert deact.json()["status"] == "inactive"
    assert deact.json()["is_active"] is False

    # Existing access token immediately blocked
    assert client.get("/api/v1/users/me", headers=target_headers).status_code == 403
    # Login blocked while inactive
    assert (
        client.post(
            "/api/v1/auth/login",
            json={"identifier": "target@example.com", "password": STRONG_PW},
        ).status_code
        == 403
    )

    with session_factory() as db:
        sessions = db.scalars(
            select(RefreshSession).where(RefreshSession.user_id == uuid.UUID(target["id"]))
        ).all()
        assert len(sessions) == 1
        assert sessions[0].is_revoked is True

    # Reactivate -> login works again
    act = client.post(
        f"/api/v1/users/{target['id']}/activate", headers=admin_headers
    )
    assert act.status_code == 200
    assert act.json()["status"] == "active"
    assert act.json()["is_active"] is True

    target_headers_2, _ = _login_headers(client, "target@example.com")
    assert client.get("/api/v1/users/me", headers=target_headers_2).status_code == 200

    # Revoke sessions -> existing access token immediately rejected with 401
    rev = client.post(
        f"/api/v1/users/{target['id']}/revoke-sessions", headers=admin_headers
    )
    assert rev.status_code == 200
    assert client.get("/api/v1/users/me", headers=target_headers_2).status_code == 401


def test_role_management_and_last_admin_protection(users_env) -> None:
    """Admins can manage roles while the last active administrator is strictly protected."""
    _app, client, session_factory, _cfg = users_env
    admin_user = _register(client, username="admin_one", email="admin1@example.com")
    _promote_to_admin(session_factory, "admin1@example.com")
    bob = _register(client, username="bob_u", email="bob@example.com")

    admin_headers, _ = _login_headers(client, "admin1@example.com")

    # List roles
    roles_res = client.get("/api/v1/users/roles", headers=admin_headers)
    assert roles_res.status_code == 200
    assert {r["name"] for r in roles_res.json()} == {"ADMIN", "USER"}

    # Last active admin cannot be deactivated, suspended, or stripped of ADMIN role
    assert (
        client.post(
            f"/api/v1/users/{admin_user['id']}/deactivate", headers=admin_headers
        ).status_code
        == 409
    )
    assert (
        client.patch(
            f"/api/v1/users/{admin_user['id']}",
            headers=admin_headers,
            json={"status": "suspended"},
        ).status_code
        == 409
    )
    assert (
        client.delete(
            f"/api/v1/users/{admin_user['id']}/roles/ADMIN", headers=admin_headers
        ).status_code
        == 409
    )

    # Assign ADMIN role to bob
    assign = client.post(
        f"/api/v1/users/{bob['id']}/roles",
        headers=admin_headers,
        json={"role_name": "ADMIN"},
    )
    assert assign.status_code == 200
    assert sorted(assign.json()["roles"]) == ["ADMIN", "USER"]

    # Duplicate role assignment rejected
    dup_role = client.post(
        f"/api/v1/users/{bob['id']}/roles",
        headers=admin_headers,
        json={"role_name": "ADMIN"},
    )
    assert dup_role.status_code == 409

    # Now two active admins exist -> bob's ADMIN role can be removed safely
    remove = client.delete(
        f"/api/v1/users/{bob['id']}/roles/ADMIN", headers=admin_headers
    )
    assert remove.status_code == 200
    assert remove.json()["roles"] == ["USER"]

    # Cannot remove a user's last remaining role (USER)
    last_role = client.delete(
        f"/api/v1/users/{bob['id']}/roles/USER", headers=admin_headers
    )
    assert last_role.status_code == 400

    with session_factory() as db:
        role_events = {
            log.event_type
            for log in db.scalars(select(AuditLog)).all()
            if log.event_type.startswith("user.")
        }
        assert "user.role_assigned" in role_events
        assert "user.role_removed" in role_events

