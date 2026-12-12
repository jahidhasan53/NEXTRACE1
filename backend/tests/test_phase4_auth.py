from collections.abc import Generator
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import Session, sessionmaker

import app.models  # noqa: F401
from app.core.config import Settings
from app.core.permissions import RoleName
from app.core.security import create_access_token, create_refresh_token, hash_password
from app.db.base import Base
from app.db.init_db import init_db
from app.db.session import get_db
from app.dependencies.auth import (
    require_admin,
    require_authenticated_user,
    verify_resource_ownership,
)
from app.main import create_application
from app.middleware.rate_limit import rate_limiter
from app.models import AuditLog, RefreshSession, Role, SecurityEvent, User, UserRole
from app.services.auth_service import AuthService

STRONG_PW = "Strong!Pass#2026"
STRONG_PW_2 = "Better!Pass#2027"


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
def auth_env(tmp_path: Path) -> Generator[tuple[FastAPI, TestClient, sessionmaker, Settings], None, None]:
    """Create an isolated file-backed SQLite app, seeded roles, and TestClient."""
    db_path = tmp_path / "phase4_auth.db"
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
        SECRET_KEY="phase4_test_secret_key_with_sufficient_entropy_32chars",
        CORS_ORIGINS="http://localhost:5173",
        RATE_LIMIT_DEFAULT_PER_MINUTE=500,
        RATE_LIMIT_LOGIN_PER_MINUTE=10,
        ACCOUNT_LOCKOUT_THRESHOLD=4,
        ACCOUNT_LOCKOUT_MINUTES=15,
    )
    app = create_application(cfg)

    def _override_get_db() -> Generator[Session, None, None]:
        db = session_factory()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _override_get_db

    # Register test-only RBAC probe routes on this isolated app instance
    @app.get("/api/v1/test-rbac/admin-only")
    def _admin_probe(admin_user: User = Depends(require_admin)) -> dict[str, str]:
        return {"admin_id": str(admin_user.id)}

    @app.get("/api/v1/test-rbac/owned/{owner_id}")
    def _ownership_probe(
        owner_id: str,
        current_user: User = Depends(require_authenticated_user),
    ) -> dict[str, str]:
        import uuid

        verify_resource_ownership(
            resource_owner_id=uuid.UUID(owner_id),
            current_user=current_user,
            allow_admin=False,
        )
        return {"owner_id": owner_id}

    with TestClient(app) as client:
        yield app, client, session_factory, cfg

    app.dependency_overrides.clear()
    engine.dispose()


def _register_user(
    client: TestClient,
    *,
    username: str = "alice_sec",
    email: str = "alice@example.com",
    password: str = STRONG_PW,
) -> dict:
    res = client.post(
        "/api/v1/auth/register",
        json={
            "username": username,
            "email": email,
            "password": password,
            "full_name": "Alice Security",
        },
    )
    assert res.status_code == 201, res.text
    return res.json()


def _login(
    client: TestClient,
    *,
    identifier: str = "alice@example.com",
    password: str = STRONG_PW,
):
    return client.post(
        "/api/v1/auth/login",
        json={"identifier": identifier, "password": password},
    )


def test_registration_password_hashing_and_duplicate_prevention(auth_env) -> None:
    """Verify Argon2id hashing, password strength, and duplicate email/username checks."""
    _app, client, session_factory, _cfg = auth_env

    weak_res = client.post(
        "/api/v1/auth/register",
        json={
            "username": "weakuser",
            "email": "weak@example.com",
            "password": "short",
        },
    )
    assert weak_res.status_code == 422

    # Contains username -> rejected by password policy
    ident_pw_res = client.post(
        "/api/v1/auth/register",
        json={
            "username": "alice_sec",
            "email": "alice@example.com",
            "password": "Alice_sec!2026",
        },
    )
    assert ident_pw_res.status_code == 422

    created = _register_user(client)
    assert created["roles"] == ["USER"]
    assert "password_hash" not in created

    with session_factory() as db:
        db_user = db.scalar(select(User).where(User.email == "alice@example.com"))
        assert db_user is not None
        assert db_user.password_hash.startswith("$argon2id$")
        assert STRONG_PW not in db_user.password_hash

    dup_email = client.post(
        "/api/v1/auth/register",
        json={
            "username": "alice_other",
            "email": "ALICE@example.com",
            "password": STRONG_PW,
        },
    )
    assert dup_email.status_code == 409

    dup_username = client.post(
        "/api/v1/auth/register",
        json={
            "username": "alice_sec",
            "email": "alice2@example.com",
            "password": STRONG_PW,
        },
    )
    assert dup_username.status_code == 409


def test_privilege_escalation_rejected_on_register(auth_env) -> None:
    """Registering with extra role fields must be rejected (mass assignment protection)."""
    _app, client, _sf, _cfg = auth_env
    res = client.post(
        "/api/v1/auth/register",
        json={
            "username": "attacker",
            "email": "attacker@example.com",
            "password": STRONG_PW,
            "roles": ["ADMIN"],
        },
    )
    assert res.status_code == 422


def test_login_cookies_me_and_invalid_credentials(auth_env) -> None:
    """Login sets HttpOnly refresh + CSRF cookies, omits refresh from body, and uses generic errors."""
    _app, client, _sf, cfg = auth_env
    _register_user(client)

    bad_pw = _login(client, identifier="alice@example.com", password="Wrong!Password#999")
    assert bad_pw.status_code == 401
    assert bad_pw.json()["detail"] == "Invalid credentials."

    unknown_user = _login(client, identifier="nobody@example.com", password="Wrong!Password#999")
    assert unknown_user.status_code == 401
    assert unknown_user.json()["detail"] == "Invalid credentials."

    ok = _login(client)
    assert ok.status_code == 200
    body = ok.json()
    assert body["token_type"] == "bearer"
    assert body["refresh_token"] is None
    assert cfg.REFRESH_COOKIE_NAME in ok.cookies
    assert cfg.CSRF_COOKIE_NAME in ok.cookies

    set_cookie_headers = ok.headers.get_list("set-cookie")
    refresh_header = next(h for h in set_cookie_headers if cfg.REFRESH_COOKIE_NAME in h)
    assert "HttpOnly" in refresh_header

    me = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {body['access_token']}"})
    assert me.status_code == 200
    assert me.json()["username"] == "alice_sec"


def test_token_signature_expiration_and_wrong_type_rejection(auth_env) -> None:
    """Expired tokens, tampered signatures, and refresh/access type confusion must fail."""
    _app, client, session_factory, cfg = auth_env
    created = _register_user(client)

    with session_factory() as db:
        user = db.scalar(select(User).where(User.email == "alice@example.com"))
        assert user is not None

        expired_access, _, _ = create_access_token(
            user_id=user.id,
            roles=["USER"],
            token_version=user.token_version,
            cfg=cfg,
            expires_delta=timedelta(seconds=-5),
        )
        valid_access, _, _ = create_access_token(
            user_id=user.id,
            roles=["USER"],
            token_version=user.token_version,
            cfg=cfg,
        )
        import uuid

        refresh_tok, _, _ = create_refresh_token(
            user_id=user.id,
            family_id=uuid.uuid4(),
            cfg=cfg,
        )

    # Expired access token
    assert (
        client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {expired_access}"}).status_code
        == 401
    )

    # Tampered signature
    tampered = valid_access[:-4] + "abcd"
    assert (
        client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {tampered}"}).status_code
        == 401
    )

    # Refresh token passed as Bearer access token
    assert (
        client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {refresh_tok}"}).status_code
        == 401
    )

    # Access token passed as refresh token
    res = client.post("/api/v1/auth/refresh", json={"refresh_token": valid_access})
    assert res.status_code == 401
    assert created["id"]


def test_csrf_protection_and_refresh_rotation_and_reuse_detection(auth_env) -> None:
    """Cookie-based refresh requires CSRF header, rotates token, and revokes family on reuse."""
    _app, client, session_factory, cfg = auth_env
    _register_user(client)
    login_res = _login(client)
    assert login_res.status_code == 200

    old_refresh = client.cookies.get(cfg.REFRESH_COOKIE_NAME)
    csrf_token = client.cookies.get(cfg.CSRF_COOKIE_NAME)
    assert old_refresh and csrf_token

    # Missing CSRF header -> 403
    no_csrf = client.post("/api/v1/auth/refresh")
    assert no_csrf.status_code == 403

    # Mismatched CSRF header -> 403
    bad_csrf = client.post(
        "/api/v1/auth/refresh",
        headers={cfg.CSRF_HEADER_NAME: "wrong-csrf-token"},
    )
    assert bad_csrf.status_code == 403

    # Valid CSRF header -> rotates token and issues new refresh cookie
    rotated = client.post(
        "/api/v1/auth/refresh",
        headers={cfg.CSRF_HEADER_NAME: csrf_token},
    )
    assert rotated.status_code == 200
    new_refresh = client.cookies.get(cfg.REFRESH_COOKIE_NAME)
    new_csrf = client.cookies.get(cfg.CSRF_COOKIE_NAME)
    assert new_refresh and new_refresh != old_refresh
    assert new_csrf

    # Replay the old rotated refresh token -> 401 + entire family revoked + security event logged
    client.cookies.set(cfg.REFRESH_COOKIE_NAME, old_refresh, path=cfg.COOKIE_PATH)
    reuse = client.post(
        "/api/v1/auth/refresh",
        headers={cfg.CSRF_HEADER_NAME: new_csrf},
    )
    assert reuse.status_code == 401
    assert "reuse" in reuse.json()["detail"].lower()

    # Subsequent refresh with the newer token in the same family must now fail too!
    client.cookies.set(cfg.REFRESH_COOKIE_NAME, new_refresh, path=cfg.COOKIE_PATH)
    post_reuse = client.post(
        "/api/v1/auth/refresh",
        headers={cfg.CSRF_HEADER_NAME: new_csrf},
    )
    assert post_reuse.status_code == 401

    with session_factory() as db:
        sessions = db.scalars(select(RefreshSession)).all()
        assert len(sessions) == 2
        assert all(s.is_revoked for s in sessions)
        sec_events = db.scalars(
            select(SecurityEvent).where(SecurityEvent.category == "token_reuse")
        ).all()
        assert len(sec_events) >= 1
        assert all(ev.severity == "high" for ev in sec_events)


def test_concurrent_refresh_requests_only_one_succeeds(auth_env) -> None:
    """Two concurrent refresh calls with the same token cannot both succeed."""
    app, client, session_factory, cfg = auth_env
    _register_user(client)
    login_res = _login(client)
    assert login_res.status_code == 200

    refresh_cookie = client.cookies.get(cfg.REFRESH_COOKIE_NAME)
    csrf_cookie = client.cookies.get(cfg.CSRF_COOKIE_NAME)
    assert refresh_cookie and csrf_cookie

    def _attempt_refresh() -> int:
        with TestClient(app) as local_client:
            local_client.cookies.set(
                cfg.REFRESH_COOKIE_NAME, refresh_cookie, path=cfg.COOKIE_PATH
            )
            local_client.cookies.set(cfg.CSRF_COOKIE_NAME, csrf_cookie, path="/")
            resp = local_client.post(
                "/api/v1/auth/refresh",
                headers={cfg.CSRF_HEADER_NAME: csrf_cookie},
            )
            return resp.status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        statuses = list(pool.map(lambda _: _attempt_refresh(), range(2)))

    assert sorted(statuses) == [200, 401]
    with session_factory() as db:
        active_sessions = db.scalars(
            select(RefreshSession).where(RefreshSession.is_revoked.is_(False))
        ).all()
        # Because the losing concurrent call triggered reuse detection, the family is revoked
        # or at most 1 session was ever issued before reuse detection revoked it.
        assert len(active_sessions) <= 1


def test_logout_and_session_revocation(auth_env) -> None:
    """Logout revokes refresh session and clears cookies; all_sessions invalidates access tokens."""
    _app, client, _sf, cfg = auth_env
    _register_user(client)
    login_res = _login(client)
    access_token = login_res.json()["access_token"]
    refresh_cookie = client.cookies.get(cfg.REFRESH_COOKIE_NAME)
    csrf_cookie = client.cookies.get(cfg.CSRF_COOKIE_NAME)
    assert refresh_cookie and csrf_cookie

    logout_res = client.post(
        "/api/v1/auth/logout",
        headers={
            "Authorization": f"Bearer {access_token}",
            cfg.CSRF_HEADER_NAME: csrf_cookie,
        },
        json={"all_sessions": True},
    )
    assert logout_res.status_code == 200

    # Access token invalidated because token_version incremented
    me_after = client.get(
        "/api/v1/auth/me", headers={"Authorization": f"Bearer {access_token}"}
    )
    assert me_after.status_code == 401

    # Refresh token revoked
    assert (
        client.post("/api/v1/auth/refresh", json={"refresh_token": refresh_cookie}).status_code
        == 401
    )


def test_change_password_and_password_reset_workflow(auth_env) -> None:
    """Verify change-password invalidates sessions and forgot/reset prevents enumeration."""
    _app, client, session_factory, cfg = auth_env
    _register_user(client)
    login_res = _login(client)
    access_token = login_res.json()["access_token"]

    # Change password
    chg = client.post(
        "/api/v1/auth/change-password",
        headers={"Authorization": f"Bearer {access_token}"},
        json={"current_password": STRONG_PW, "new_password": STRONG_PW_2},
    )
    assert chg.status_code == 200

    # Old access token rejected
    assert (
        client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {access_token}"}).status_code
        == 401
    )

    # Forgot password returns identical message for existing & non-existing emails
    rate_limiter.reset()
    f1 = client.post("/api/v1/auth/forgot-password", json={"email": "alice@example.com"})
    f2 = client.post("/api/v1/auth/forgot-password", json={"email": "unknown@example.com"})
    assert f1.status_code == 200 and f2.status_code == 200
    assert f1.json()["message"] == f2.json()["message"]

    # Generate reset token via service to simulate email delivery and test single-use reset
    with session_factory() as db:
        _, raw_reset = AuthService().request_password_reset(
            db,
            email="alice@example.com",
            cfg=cfg,
            ip_address="127.0.0.1",
            user_agent="pytest",
            request_id="req-reset",
        )
        assert raw_reset is not None

    reset_ok = client.post(
        "/api/v1/auth/reset-password",
        json={"token": raw_reset, "new_password": "Third!Strong#Password2028"},
    )
    assert reset_ok.status_code == 200

    # Reusing same reset token fails
    reset_reuse = client.post(
        "/api/v1/auth/reset-password",
        json={"token": raw_reset, "new_password": "Fourth!Strong#Password2029"},
    )
    assert reset_reuse.status_code == 400

    # New password works
    rate_limiter.reset()
    assert (
        _login(client, identifier="alice@example.com", password="Third!Strong#Password2028").status_code
        == 200
    )


def test_rbac_admin_user_and_cross_user_access_prevention(auth_env) -> None:
    """Verify default-deny RBAC, ADMIN enforcement, and cross-user IDOR prevention."""
    _app, client, session_factory, _cfg = auth_env
    user_a = _register_user(client, username="user_a", email="a@example.com")
    user_b = _register_user(client, username="user_b", email="b@example.com")

    login_a = _login(client, identifier="a@example.com").json()
    token_a = login_a["access_token"]

    # Unauthenticated -> 401
    assert client.get("/api/v1/test-rbac/admin-only").status_code == 401

    # Standard USER -> 403 on admin route
    assert (
        client.get(
            "/api/v1/test-rbac/admin-only",
            headers={"Authorization": f"Bearer {token_a}"},
        ).status_code
        == 403
    )

    # Cross-user access prevention -> 403 on B's resource, 200 on own resource
    assert (
        client.get(
            f"/api/v1/test-rbac/owned/{user_a['id']}",
            headers={"Authorization": f"Bearer {token_a}"},
        ).status_code
        == 200
    )
    assert (
        client.get(
            f"/api/v1/test-rbac/owned/{user_b['id']}",
            headers={"Authorization": f"Bearer {token_a}"},
        ).status_code
        == 403
    )

    # Promote user_b to ADMIN in DB and verify access
    with session_factory() as db:
        admin_role = db.scalar(select(Role).where(Role.name == RoleName.ADMIN.value))
        assert admin_role is not None
        db.add(UserRole(user_id=db.scalar(select(User.id).where(User.email == "b@example.com")), role_id=admin_role.id))
        db.commit()

    login_b = _login(client, identifier="b@example.com").json()
    assert (
        client.get(
            "/api/v1/test-rbac/admin-only",
            headers={"Authorization": f"Bearer {login_b['access_token']}"},
        ).status_code
        == 200
    )


def test_temporary_lockout_and_audit_secret_redaction(auth_env) -> None:
    """Repeated failed logins trigger temporary cooldown (never permanent lock) and logs hide secrets."""
    _app, client, session_factory, _cfg = auth_env
    _register_user(client)

    for _ in range(4):
        res = _login(client, password="Wrong!Password#111")
        assert res.status_code == 401

    # 5th attempt triggers temporary lockout (429)
    locked_res = _login(client, password="Wrong!Password#111")
    assert locked_res.status_code == 429

    # Simulate cooldown expiry -> user is NOT permanently locked
    with session_factory() as db:
        user = db.scalar(select(User).where(User.email == "alice@example.com"))
        assert user is not None
        assert user.status == "active"
        assert user.is_active is True
        user.locked_until = datetime.now(timezone.utc) - timedelta(seconds=1)
        db.commit()

    rate_limiter.reset()
    recovered = _login(client, password=STRONG_PW)
    assert recovered.status_code == 200

    with session_factory() as db:
        logs = db.scalars(select(AuditLog)).all()
        assert len(logs) >= 5
        serialized = str([log.details for log in logs])
        assert STRONG_PW not in serialized
        assert "Wrong!Password#111" not in serialized

