import uuid
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.security import (
    PasswordPolicyError,
    TokenValidationError,
    create_access_token,
    create_refresh_token,
    decode_token,
    generate_secure_token,
    hash_password,
    hash_token,
    password_needs_rehash,
    validate_password_strength,
    verify_dummy_password,
    verify_password,
)
from app.middleware.rate_limit import rate_limiter
from app.models.user import User
from app.repositories.refresh_session_repository import RefreshSessionRepository
from app.repositories.user_repository import UserRepository
from app.schemas.auth import AuthUserResponse, RegisterRequest, TokenResponse
from app.services.audit_helper import (
    ensure_utc as _ensure_utc,
    record_audit_event as _record_audit,
    record_security_event as _record_security_event,
)

_GENERIC_LOGIN_FAILURE = "Invalid credentials."
_GENERIC_FORGOT_PASSWORD_MSG = (
    "If an account matching that email exists, password reset instructions have been processed."
)


class AuthService:
    """Authentication, token lifecycle, and account security business logic."""

    def __init__(
        self,
        *,
        user_repo: UserRepository | None = None,
        refresh_repo: RefreshSessionRepository | None = None,
    ) -> None:
        self.user_repo = user_repo or UserRepository()
        self.refresh_repo = refresh_repo or RefreshSessionRepository()

    def to_auth_user(self, user: User) -> AuthUserResponse:
        return AuthUserResponse(
            id=user.id,
            username=user.username,
            email=user.email,
            full_name=user.full_name,
            status=user.status,
            is_active=user.is_active,
            is_verified=user.is_verified,
            roles=self.user_repo.extract_role_names(user),
            last_login_at=user.last_login_at,
            created_at=user.created_at,
        )

    def register(
        self,
        db: Session,
        *,
        payload: RegisterRequest,
        ip_address: str | None,
        user_agent: str | None,
        request_id: str | None,
    ) -> AuthUserResponse:
        """Register a new standard USER account with Argon2id hashing."""
        try:
            validate_password_strength(
                payload.password,
                username=payload.username,
                email=str(payload.email),
            )
        except PasswordPolicyError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=str(exc),
            ) from exc

        if self.user_repo.get_by_email(db, str(payload.email)) is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="An account with this email or username already exists.",
            )
        if self.user_repo.get_by_username(db, payload.username) is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="An account with this email or username already exists.",
            )

        pw_hash = hash_password(payload.password)
        try:
            user = self.user_repo.create_user(
                db,
                username=payload.username,
                email=str(payload.email),
                password_hash=pw_hash,
                full_name=payload.full_name,
            )
            _record_audit(
                db,
                actor=user,
                event_type="auth.register",
                resource_type="user",
                resource_id=str(user.id),
                action="register",
                outcome="success",
                ip_address=ip_address,
                user_agent=user_agent,
                request_id=request_id,
            )
            db.commit()
        except IntegrityError as exc:
            db.rollback()
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="An account with this email or username already exists.",
            ) from exc

        refreshed = self.user_repo.get_by_id(db, user.id) or user
        return self.to_auth_user(refreshed)

    def login(
        self,
        db: Session,
        *,
        identifier: str,
        password: str,
        cfg: Settings,
        ip_address: str | None,
        user_agent: str | None,
        request_id: str | None,
        include_refresh_in_body: bool = False,
    ) -> tuple[TokenResponse, str, str]:
        """Authenticate credentials, enforce throttling, and issue tokens."""
        client_key = ip_address or "unknown"
        ident_key = identifier.strip().lower()
        allowed_ip, retry_ip = rate_limiter.check(
            f"login:ip:{client_key}",
            limit=cfg.RATE_LIMIT_LOGIN_PER_MINUTE,
            window_seconds=60,
        )
        allowed_ident, retry_ident = rate_limiter.check(
            f"login:ident:{ident_key}",
            limit=cfg.RATE_LIMIT_LOGIN_PER_MINUTE,
            window_seconds=60,
        )
        if not allowed_ip or not allowed_ident:
            retry_after = max(retry_ip, retry_ident, 1)
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Too many login attempts. Please try again later.",
                headers={"Retry-After": str(retry_after)},
            )

        now = datetime.now(timezone.utc)
        user = self.user_repo.get_by_identifier(db, identifier)

        if user is None:
            verify_dummy_password(password)
            _record_audit(
                db,
                event_type="auth.login",
                resource_type="user",
                action="login",
                outcome="failure",
                ip_address=ip_address,
                user_agent=user_agent,
                request_id=request_id,
                details={"reason": "invalid_credentials"},
            )
            db.commit()
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail=_GENERIC_LOGIN_FAILURE,
            )

        if user.locked_until is not None:
            if _ensure_utc(user.locked_until) > now:
                _record_audit(
                    db,
                    actor=user,
                    event_type="auth.login",
                    resource_type="user",
                    resource_id=str(user.id),
                    action="login",
                    outcome="denied",
                    ip_address=ip_address,
                    user_agent=user_agent,
                    request_id=request_id,
                    details={"reason": "temporary_lockout"},
                )
                db.commit()
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail="Too many failed login attempts. Please try again later.",
                    headers={"Retry-After": str(cfg.ACCOUNT_LOCKOUT_MINUTES * 60)},
                )
            # Cooldown expired: grant a fresh attempt window
            user.failed_login_attempts = 0
            user.locked_until = None

        if not verify_password(password, user.password_hash):
            user.failed_login_attempts += 1
            if user.failed_login_attempts >= cfg.ACCOUNT_LOCKOUT_THRESHOLD:
                user.locked_until = now + timedelta(minutes=cfg.ACCOUNT_LOCKOUT_MINUTES)
                _record_security_event(
                    db,
                    user_id=user.id,
                    category="auth_anomaly",
                    severity="medium",
                    title="Temporary login cooldown triggered",
                    description="Repeated failed login attempts triggered temporary cooldown.",
                    source_ip=ip_address,
                    details={"failed_attempts": user.failed_login_attempts},
                )
            _record_audit(
                db,
                actor=user,
                event_type="auth.login",
                resource_type="user",
                resource_id=str(user.id),
                action="login",
                outcome="failure",
                ip_address=ip_address,
                user_agent=user_agent,
                request_id=request_id,
                details={"reason": "invalid_credentials"},
            )
            db.commit()
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail=_GENERIC_LOGIN_FAILURE,
            )

        if not user.is_active or user.status != "active":
            _record_audit(
                db,
                actor=user,
                event_type="auth.login",
                resource_type="user",
                resource_id=str(user.id),
                action="login",
                outcome="denied",
                ip_address=ip_address,
                user_agent=user_agent,
                request_id=request_id,
                details={"reason": "account_inactive"},
            )
            db.commit()
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Account is inactive or disabled.",
            )

        # Upgrade Argon2id hash if parameters evolved
        if password_needs_rehash(user.password_hash):
            user.password_hash = hash_password(password)

        user.failed_login_attempts = 0
        user.locked_until = None
        user.last_login_at = now

        roles = self.user_repo.extract_role_names(user)
        access_token, _access_jti, _access_exp = create_access_token(
            user_id=user.id,
            roles=roles,
            token_version=user.token_version,
            cfg=cfg,
        )
        family_id = uuid.uuid4()
        refresh_token, refresh_jti, refresh_exp = create_refresh_token(
            user_id=user.id,
            family_id=family_id,
            cfg=cfg,
        )
        csrf_token = generate_secure_token(24)

        self.refresh_repo.create_session(
            db,
            user_id=user.id,
            family_id=family_id,
            token_jti=refresh_jti,
            token_hash=hash_token(refresh_token),
            expires_at=refresh_exp,
            ip_address=ip_address,
            user_agent=user_agent,
        )
        _record_audit(
            db,
            actor=user,
            event_type="auth.login",
            resource_type="user",
            resource_id=str(user.id),
            action="login",
            outcome="success",
            ip_address=ip_address,
            user_agent=user_agent,
            request_id=request_id,
        )
        db.commit()

        token_response = TokenResponse(
            access_token=access_token,
            expires_in=cfg.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
            refresh_token=refresh_token if include_refresh_in_body else None,
            user=self.to_auth_user(user),
        )
        return token_response, refresh_token, csrf_token

    def refresh_tokens(
        self,
        db: Session,
        *,
        raw_refresh_token: str,
        cfg: Settings,
        ip_address: str | None,
        user_agent: str | None,
        request_id: str | None,
        include_refresh_in_body: bool = False,
    ) -> tuple[TokenResponse, str, str]:
        """Atomically rotate a refresh token and detect token reuse."""
        try:
            payload = decode_token(raw_refresh_token, expected_type="refresh", cfg=cfg)
        except TokenValidationError as exc:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid or expired refresh token.",
            ) from exc

        token_hash = hash_token(raw_refresh_token)
        existing_session = self.refresh_repo.get_by_token_hash(db, token_hash)
        if existing_session is None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Refresh session not found.",
            )

        now = datetime.now(timezone.utc)
        user = self.user_repo.get_by_id(db, existing_session.user_id)
        if user is None or not user.is_active or user.status != "active":
            self.refresh_repo.revoke_all_for_user(
                db, user_id=existing_session.user_id, reason="account_disabled", now=now
            )
            db.commit()
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Account is inactive or disabled.",
            )

        if _ensure_utc(existing_session.expires_at) <= now:
            self.refresh_repo.revoke_session(
                db, session_id=existing_session.id, reason="expired", now=now
            )
            db.commit()
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Refresh token has expired.",
            )

        # Atomic check-and-revoke protects against concurrent refresh races and reuse.
        claimed = self.refresh_repo.claim_for_rotation(
            db, session_id=existing_session.id, now=now
        )
        if not claimed:
            self.refresh_repo.revoke_family(
                db,
                family_id=existing_session.family_id,
                reason="reuse_detected",
                now=now,
            )
            _record_security_event(
                db,
                user_id=user.id,
                category="token_reuse",
                severity="high",
                title="Refresh token reuse detected",
                description="A previously rotated or revoked refresh token was replayed; session family revoked.",
                source_ip=ip_address,
                details={"family_id": str(existing_session.family_id)},
            )
            _record_audit(
                db,
                actor=user,
                event_type="auth.refresh_reuse_detected",
                resource_type="refresh_session",
                resource_id=str(existing_session.id),
                action="refresh",
                outcome="denied",
                ip_address=ip_address,
                user_agent=user_agent,
                request_id=request_id,
            )
            db.commit()
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Refresh token reuse detected. Please sign in again.",
            )

        if str(existing_session.token_jti) != str(payload["jti"]):
            self.refresh_repo.revoke_family(
                db,
                family_id=existing_session.family_id,
                reason="jti_mismatch",
                now=now,
            )
            db.commit()
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid refresh session.",
            )

        roles = self.user_repo.extract_role_names(user)
        new_access_token, _, _ = create_access_token(
            user_id=user.id,
            roles=roles,
            token_version=user.token_version,
            cfg=cfg,
        )
        new_refresh_token, new_jti, new_exp = create_refresh_token(
            user_id=user.id,
            family_id=existing_session.family_id,
            cfg=cfg,
        )
        new_csrf_token = generate_secure_token(24)

        new_session = self.refresh_repo.create_session(
            db,
            user_id=user.id,
            family_id=existing_session.family_id,
            token_jti=new_jti,
            token_hash=hash_token(new_refresh_token),
            expires_at=new_exp,
            ip_address=ip_address,
            user_agent=user_agent,
        )
        self.refresh_repo.link_replacement(
            db, old_session_id=existing_session.id, new_session_id=new_session.id
        )
        _record_audit(
            db,
            actor=user,
            event_type="auth.refresh",
            resource_type="refresh_session",
            resource_id=str(new_session.id),
            action="refresh",
            outcome="success",
            ip_address=ip_address,
            user_agent=user_agent,
            request_id=request_id,
        )
        db.commit()

        token_response = TokenResponse(
            access_token=new_access_token,
            expires_in=cfg.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
            refresh_token=new_refresh_token if include_refresh_in_body else None,
            user=self.to_auth_user(user),
        )
        return token_response, new_refresh_token, new_csrf_token

    def logout(
        self,
        db: Session,
        *,
        raw_refresh_token: str | None,
        current_user: User | None,
        all_sessions: bool,
        cfg: Settings,
        ip_address: str | None,
        user_agent: str | None,
        request_id: str | None,
    ) -> None:
        """Revoke the current refresh session or all sessions for the user."""
        now = datetime.now(timezone.utc)
        target_user = current_user

        if raw_refresh_token:
            try:
                decode_token(raw_refresh_token, expected_type="refresh", cfg=cfg)
                session = self.refresh_repo.get_by_token_hash(
                    db, hash_token(raw_refresh_token)
                )
            except TokenValidationError:
                session = None

            if session is not None:
                if target_user is None:
                    target_user = self.user_repo.get_by_id(db, session.user_id)
                if all_sessions:
                    self.refresh_repo.revoke_all_for_user(
                        db, user_id=session.user_id, reason="logout_all", now=now
                    )
                else:
                    self.refresh_repo.revoke_session(
                        db, session_id=session.id, reason="logout", now=now
                    )
        elif all_sessions and target_user is not None:
            self.refresh_repo.revoke_all_for_user(
                db, user_id=target_user.id, reason="logout_all", now=now
            )

        if all_sessions and target_user is not None:
            target_user.token_version += 1

        _record_audit(
            db,
            actor=target_user,
            event_type="auth.logout_all" if all_sessions else "auth.logout",
            resource_type="user",
            resource_id=str(target_user.id) if target_user else None,
            action="logout",
            outcome="success",
            ip_address=ip_address,
            user_agent=user_agent,
            request_id=request_id,
        )
        db.commit()

    def change_password(
        self,
        db: Session,
        *,
        user: User,
        current_password: str,
        new_password: str,
        ip_address: str | None,
        user_agent: str | None,
        request_id: str | None,
    ) -> None:
        """Change password and immediately invalidate all active tokens and sessions."""
        if not verify_password(current_password, user.password_hash):
            _record_audit(
                db,
                actor=user,
                event_type="auth.change_password",
                resource_type="user",
                resource_id=str(user.id),
                action="update",
                outcome="failure",
                ip_address=ip_address,
                user_agent=user_agent,
                request_id=request_id,
            )
            db.commit()
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Current password is incorrect.",
            )

        if verify_password(new_password, user.password_hash):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="New password must differ from your current password.",
            )

        try:
            validate_password_strength(
                new_password, username=user.username, email=user.email
            )
        except PasswordPolicyError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=str(exc),
            ) from exc

        now = datetime.now(timezone.utc)
        user.password_hash = hash_password(new_password)
        user.password_changed_at = now
        user.token_version += 1

        self.refresh_repo.revoke_all_for_user(
            db, user_id=user.id, reason="password_changed", now=now
        )
        _record_audit(
            db,
            actor=user,
            event_type="auth.change_password",
            resource_type="user",
            resource_id=str(user.id),
            action="update",
            outcome="success",
            ip_address=ip_address,
            user_agent=user_agent,
            request_id=request_id,
        )
        db.commit()

    def request_password_reset(
        self,
        db: Session,
        *,
        email: str,
        cfg: Settings,
        ip_address: str | None,
        user_agent: str | None,
        request_id: str | None,
    ) -> tuple[str, str | None]:
        """
        Initiate password reset without leaking whether the email exists.

        Returns (generic_message, raw_token_for_delivery_pipeline_or_none).
        """
        client_key = ip_address or "unknown"
        allowed, retry_after = rate_limiter.check(
            f"forgot_pw:ip:{client_key}",
            limit=cfg.RATE_LIMIT_LOGIN_PER_MINUTE,
            window_seconds=60,
        )
        if not allowed:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Too many password reset requests. Please try again later.",
                headers={"Retry-After": str(retry_after)},
            )

        user = self.user_repo.get_by_email(db, email)
        raw_token: str | None = None
        if user is not None and user.is_active and user.status == "active":
            raw_token = generate_secure_token(32)
            expires_at = datetime.now(timezone.utc) + timedelta(
                minutes=cfg.PASSWORD_RESET_TOKEN_EXPIRE_MINUTES
            )
            self.refresh_repo.create_password_reset_token(
                db,
                user_id=user.id,
                token_hash=hash_token(raw_token),
                expires_at=expires_at,
                requested_ip=ip_address,
            )
            _record_audit(
                db,
                actor=user,
                event_type="auth.password_reset_requested",
                resource_type="user",
                resource_id=str(user.id),
                action="request_reset",
                outcome="success",
                ip_address=ip_address,
                user_agent=user_agent,
                request_id=request_id,
            )
        else:
            _record_audit(
                db,
                event_type="auth.password_reset_requested",
                resource_type="user",
                action="request_reset",
                outcome="success",
                ip_address=ip_address,
                user_agent=user_agent,
                request_id=request_id,
                details={"account_matched": False},
            )
        db.commit()
        return _GENERIC_FORGOT_PASSWORD_MSG, raw_token

    def reset_password(
        self,
        db: Session,
        *,
        raw_token: str,
        new_password: str,
        ip_address: str | None,
        user_agent: str | None,
        request_id: str | None,
    ) -> None:
        """Complete password reset using a single-use token and revoke all sessions."""
        now = datetime.now(timezone.utc)
        record = self.refresh_repo.get_reset_token_by_hash(db, hash_token(raw_token))
        if (
            record is None
            or record.used_at is not None
            or _ensure_utc(record.expires_at) <= now
        ):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid or expired password reset token.",
            )

        user = self.user_repo.get_by_id(db, record.user_id)
        if user is None or not user.is_active or user.status != "active":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid or expired password reset token.",
            )

        try:
            validate_password_strength(
                new_password, username=user.username, email=user.email
            )
        except PasswordPolicyError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=str(exc),
            ) from exc

        if not self.refresh_repo.mark_reset_token_used(db, token_id=record.id, now=now):
            db.rollback()
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid or expired password reset token.",
            )

        user.password_hash = hash_password(new_password)
        user.password_changed_at = now
        user.token_version += 1
        user.failed_login_attempts = 0
        user.locked_until = None

        self.refresh_repo.revoke_all_for_user(
            db, user_id=user.id, reason="password_reset", now=now
        )
        _record_audit(
            db,
            actor=user,
            event_type="auth.password_reset_completed",
            resource_type="user",
            resource_id=str(user.id),
            action="reset_password",
            outcome="success",
            ip_address=ip_address,
            user_agent=user_agent,
            request_id=request_id,
        )
        db.commit()
