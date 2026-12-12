"""
Cryptographic, password, JWT, cookie, and CSRF security utilities for NEXTRACE.

NEXTRACE is strictly a consent-based cybersecurity testing and monitoring platform.
All sensitive sensor or telemetry actions must enforce explicit user consent.
"""

import hashlib
import re
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from typing import Any, Literal

import jwt
from argon2 import PasswordHasher, Type
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from fastapi import HTTPException, Request, Response, status
from jwt import InvalidTokenError

from app.core.config import Settings

_password_hasher = PasswordHasher(
    time_cost=3,
    memory_cost=65536,
    parallelism=4,
    hash_len=32,
    salt_len=16,
    type=Type.ID,
)

_SPECIAL_CHAR_RE = re.compile(r"[^A-Za-z0-9\s]")


@lru_cache(maxsize=1)
def _get_dummy_password_hash() -> str:
    """Lazy-compute an Argon2id dummy hash for constant-time unknown-user checks."""
    return _password_hasher.hash("Nextrace$Timing#Guard!2026")


class TokenValidationError(Exception):
    """Raised when a JWT fails signature, claim, expiration, or type checks."""


class PasswordPolicyError(ValueError):
    """Raised when a password violates NEXTRACE complexity rules."""


def hash_password(password: str) -> str:
    """Hash a plaintext password using Argon2id."""
    return _password_hasher.hash(password)


def verify_password(plain_password: str, password_hash: str) -> bool:
    """Verify a plaintext password against a stored Argon2id hash."""
    if not plain_password or not password_hash:
        return False
    try:
        return _password_hasher.verify(password_hash, plain_password)
    except (VerifyMismatchError, InvalidHashError, VerificationError):
        return False


def verify_dummy_password(plain_password: str) -> None:
    """Run Argon2id verification against a dummy hash to equalize login timing."""
    verify_password(plain_password, _get_dummy_password_hash())


def password_needs_rehash(password_hash: str) -> bool:
    """Return True if stored hash parameters should be upgraded."""
    try:
        return _password_hasher.check_needs_rehash(password_hash)
    except InvalidHashError:
        return True


def validate_password_strength(
    password: str,
    *,
    username: str | None = None,
    email: str | None = None,
) -> None:
    """Enforce strong password rules (min 12 chars, mixed classes, no user identifiers)."""
    if len(password) < 12 or len(password) > 128:
        raise PasswordPolicyError("Password must be between 12 and 128 characters long.")
    if password != password.strip():
        raise PasswordPolicyError("Password must not begin or end with whitespace.")
    if not any(ch.isupper() for ch in password):
        raise PasswordPolicyError("Password must include at least one uppercase letter.")
    if not any(ch.islower() for ch in password):
        raise PasswordPolicyError("Password must include at least one lowercase letter.")
    if not any(ch.isdigit() for ch in password):
        raise PasswordPolicyError("Password must include at least one digit.")
    if not _SPECIAL_CHAR_RE.search(password):
        raise PasswordPolicyError("Password must include at least one special character.")

    lower_pw = password.lower()
    if username and len(username.strip()) >= 3 and username.strip().lower() in lower_pw:
        raise PasswordPolicyError("Password must not contain your username.")
    if email and "@" in email:
        local_part = email.split("@", 1)[0].strip().lower()
        if len(local_part) >= 3 and local_part in lower_pw:
            raise PasswordPolicyError("Password must not contain your email address.")


def hash_token(raw_token: str) -> str:
    """Compute a deterministic SHA-256 hex digest for opaque/refresh token storage."""
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def generate_secure_token(nbytes: int = 32) -> str:
    """Generate a cryptographically secure URL-safe random token."""
    return secrets.token_urlsafe(nbytes)


def _require_signing_key(cfg: Settings) -> str:
    key = cfg.SECRET_KEY.strip()
    if not key:
        raise RuntimeError("SECRET_KEY must be configured to sign or verify JWT tokens.")
    return key


def create_access_token(
    *,
    user_id: uuid.UUID,
    roles: list[str],
    token_version: int,
    cfg: Settings,
    expires_delta: timedelta | None = None,
) -> tuple[str, uuid.UUID, datetime]:
    """Create a short-lived signed JWT access token without sensitive claims."""
    now = datetime.now(timezone.utc)
    delta = expires_delta or timedelta(minutes=cfg.ACCESS_TOKEN_EXPIRE_MINUTES)
    expires_at = now + delta
    jti = uuid.uuid4()

    payload: dict[str, Any] = {
        "sub": str(user_id),
        "jti": str(jti),
        "iss": cfg.JWT_ISSUER,
        "aud": cfg.JWT_AUDIENCE,
        "iat": int(now.timestamp()),
        "nbf": int(now.timestamp()),
        "exp": int(expires_at.timestamp()),
        "typ": "access",
        "ver": token_version,
        "roles": sorted(set(roles)),
    }
    encoded = jwt.encode(payload, _require_signing_key(cfg), algorithm=cfg.JWT_ALGORITHM)
    return encoded, jti, expires_at


def create_refresh_token(
    *,
    user_id: uuid.UUID,
    family_id: uuid.UUID,
    cfg: Settings,
    expires_delta: timedelta | None = None,
) -> tuple[str, uuid.UUID, datetime]:
    """Create a signed JWT refresh token bound to a rotation family."""
    now = datetime.now(timezone.utc)
    delta = expires_delta or timedelta(days=cfg.REFRESH_TOKEN_EXPIRE_DAYS)
    expires_at = now + delta
    jti = uuid.uuid4()

    payload: dict[str, Any] = {
        "sub": str(user_id),
        "jti": str(jti),
        "fam": str(family_id),
        "iss": cfg.JWT_ISSUER,
        "aud": cfg.JWT_AUDIENCE,
        "iat": int(now.timestamp()),
        "nbf": int(now.timestamp()),
        "exp": int(expires_at.timestamp()),
        "typ": "refresh",
    }
    encoded = jwt.encode(payload, _require_signing_key(cfg), algorithm=cfg.JWT_ALGORITHM)
    return encoded, jti, expires_at


def decode_token(
    token: str,
    *,
    expected_type: Literal["access", "refresh"],
    cfg: Settings,
) -> dict[str, Any]:
    """Decode and strictly validate JWT signature, issuer, audience, expiry, and type."""
    try:
        payload = jwt.decode(
            token,
            _require_signing_key(cfg),
            algorithms=[cfg.JWT_ALGORITHM],
            issuer=cfg.JWT_ISSUER,
            audience=cfg.JWT_AUDIENCE,
            options={
                "require": ["sub", "jti", "iss", "aud", "iat", "nbf", "exp", "typ"],
                "verify_signature": True,
                "verify_exp": True,
                "verify_nbf": True,
                "verify_iat": True,
                "verify_iss": True,
                "verify_aud": True,
            },
        )
    except (InvalidTokenError, RuntimeError) as exc:
        raise TokenValidationError("Invalid or expired token.") from exc

    if payload.get("typ") != expected_type:
        raise TokenValidationError("Invalid token type.")

    try:
        uuid.UUID(str(payload["sub"]))
        uuid.UUID(str(payload["jti"]))
        if expected_type == "refresh":
            uuid.UUID(str(payload.get("fam")))
    except (ValueError, KeyError, TypeError) as exc:
        raise TokenValidationError("Malformed token identifiers.") from exc

    return payload


def set_auth_cookies(
    response: Response,
    *,
    refresh_token: str,
    csrf_token: str,
    cfg: Settings,
) -> None:
    """Attach HttpOnly refresh cookie and double-submit CSRF cookie."""
    max_age = cfg.REFRESH_TOKEN_EXPIRE_DAYS * 24 * 60 * 60
    secure = cfg.effective_cookie_secure

    response.set_cookie(
        key=cfg.REFRESH_COOKIE_NAME,
        value=refresh_token,
        max_age=max_age,
        path=cfg.COOKIE_PATH,
        httponly=True,
        secure=secure,
        samesite=cfg.COOKIE_SAMESITE,
    )
    response.set_cookie(
        key=cfg.CSRF_COOKIE_NAME,
        value=csrf_token,
        max_age=max_age,
        path="/",
        httponly=False,
        secure=secure,
        samesite=cfg.COOKIE_SAMESITE,
    )


def clear_auth_cookies(response: Response, *, cfg: Settings) -> None:
    """Expire refresh and CSRF cookies on logout or session invalidation."""
    secure = cfg.effective_cookie_secure
    response.delete_cookie(
        key=cfg.REFRESH_COOKIE_NAME,
        path=cfg.COOKIE_PATH,
        httponly=True,
        secure=secure,
        samesite=cfg.COOKIE_SAMESITE,
    )
    response.delete_cookie(
        key=cfg.CSRF_COOKIE_NAME,
        path="/",
        httponly=False,
        secure=secure,
        samesite=cfg.COOKIE_SAMESITE,
    )


def verify_csrf_double_submit(request: Request, *, cfg: Settings) -> None:
    """Enforce double-submit CSRF check whenever cookie-based auth is used."""
    csrf_cookie = request.cookies.get(cfg.CSRF_COOKIE_NAME, "")
    csrf_header = request.headers.get(cfg.CSRF_HEADER_NAME, "")
    if not csrf_cookie or not csrf_header or not secrets.compare_digest(csrf_cookie, csrf_header):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="CSRF validation failed.",
        )
