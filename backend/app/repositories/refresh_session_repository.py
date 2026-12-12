import uuid
from datetime import datetime, timezone

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.models.refresh_session import PasswordResetToken, RefreshSession


class RefreshSessionRepository:
    """Data access layer for hashed refresh sessions and password reset tokens."""

    def create_session(
        self,
        db: Session,
        *,
        user_id: uuid.UUID,
        family_id: uuid.UUID,
        token_jti: uuid.UUID,
        token_hash: str,
        expires_at: datetime,
        ip_address: str | None,
        user_agent: str | None,
    ) -> RefreshSession:
        session = RefreshSession(
            user_id=user_id,
            family_id=family_id,
            token_jti=token_jti,
            token_hash=token_hash,
            expires_at=expires_at,
            ip_address=ip_address,
            user_agent=user_agent[:255] if user_agent else None,
            is_revoked=False,
        )
        db.add(session)
        db.flush()
        return session

    def get_by_token_hash(self, db: Session, token_hash: str) -> RefreshSession | None:
        return db.scalar(
            select(RefreshSession).where(RefreshSession.token_hash == token_hash)
        )

    def claim_for_rotation(
        self,
        db: Session,
        *,
        session_id: uuid.UUID,
        now: datetime,
    ) -> bool:
        """
        Atomically transition a refresh session from active to rotated.

        Returns True only for the single winner in concurrent refresh races.
        """
        stmt = (
            update(RefreshSession)
            .where(
                RefreshSession.id == session_id,
                RefreshSession.is_revoked.is_(False),
            )
            .values(
                is_revoked=True,
                revoked_at=now,
                revocation_reason="rotated",
                last_used_at=now,
                updated_at=now,
            )
        )
        result = db.execute(stmt)
        return result.rowcount == 1

    def link_replacement(
        self,
        db: Session,
        *,
        old_session_id: uuid.UUID,
        new_session_id: uuid.UUID,
    ) -> None:
        stmt = (
            update(RefreshSession)
            .where(RefreshSession.id == old_session_id)
            .values(replaced_by_session_id=new_session_id)
        )
        db.execute(stmt)

    def revoke_session(
        self,
        db: Session,
        *,
        session_id: uuid.UUID,
        reason: str,
        now: datetime | None = None,
    ) -> int:
        ts = now or datetime.now(timezone.utc)
        stmt = (
            update(RefreshSession)
            .where(
                RefreshSession.id == session_id,
                RefreshSession.is_revoked.is_(False),
            )
            .values(
                is_revoked=True,
                revoked_at=ts,
                revocation_reason=reason,
                updated_at=ts,
            )
        )
        return int(db.execute(stmt).rowcount or 0)

    def revoke_family(
        self,
        db: Session,
        *,
        family_id: uuid.UUID,
        reason: str,
        now: datetime | None = None,
    ) -> int:
        ts = now or datetime.now(timezone.utc)
        stmt = (
            update(RefreshSession)
            .where(
                RefreshSession.family_id == family_id,
                RefreshSession.is_revoked.is_(False),
            )
            .values(
                is_revoked=True,
                revoked_at=ts,
                revocation_reason=reason,
                updated_at=ts,
            )
        )
        return int(db.execute(stmt).rowcount or 0)

    def revoke_all_for_user(
        self,
        db: Session,
        *,
        user_id: uuid.UUID,
        reason: str,
        now: datetime | None = None,
    ) -> int:
        ts = now or datetime.now(timezone.utc)
        stmt = (
            update(RefreshSession)
            .where(
                RefreshSession.user_id == user_id,
                RefreshSession.is_revoked.is_(False),
            )
            .values(
                is_revoked=True,
                revoked_at=ts,
                revocation_reason=reason,
                updated_at=ts,
            )
        )
        return int(db.execute(stmt).rowcount or 0)

    def create_password_reset_token(
        self,
        db: Session,
        *,
        user_id: uuid.UUID,
        token_hash: str,
        expires_at: datetime,
        requested_ip: str | None,
    ) -> PasswordResetToken:
        record = PasswordResetToken(
            user_id=user_id,
            token_hash=token_hash,
            expires_at=expires_at,
            requested_ip=requested_ip,
        )
        db.add(record)
        db.flush()
        return record

    def get_reset_token_by_hash(
        self, db: Session, token_hash: str
    ) -> PasswordResetToken | None:
        return db.scalar(
            select(PasswordResetToken).where(PasswordResetToken.token_hash == token_hash)
        )

    def mark_reset_token_used(
        self,
        db: Session,
        *,
        token_id: uuid.UUID,
        now: datetime,
    ) -> bool:
        stmt = (
            update(PasswordResetToken)
            .where(
                PasswordResetToken.id == token_id,
                PasswordResetToken.used_at.is_(None),
            )
            .values(used_at=now, updated_at=now)
        )
        return int(db.execute(stmt).rowcount or 0) == 1

