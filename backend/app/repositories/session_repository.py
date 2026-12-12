import uuid
from datetime import datetime
from typing import Literal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.testing_session import TestingSession
from app.models.user import User


def _escape_like(term: str) -> str:
    """Escape SQL LIKE wildcards so search strings are matched literally."""
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


class SessionRepository:
    """Data access layer for consent-based TestingSession records."""

    def lock_user_for_session_op(self, db: Session, user_id: uuid.UUID) -> None:
        """Acquire a row lock on PostgreSQL to serialize per-user active session limit checks."""
        if db.bind is not None and db.bind.dialect.name == "postgresql":
            db.execute(select(User.id).where(User.id == user_id).with_for_update())

    def get_by_id(
        self,
        db: Session,
        session_id: uuid.UUID,
        *,
        include_deleted: bool = False,
    ) -> TestingSession | None:
        stmt = select(TestingSession).where(TestingSession.id == session_id)
        if not include_deleted:
            stmt = stmt.where(TestingSession.is_deleted.is_(False))
        return db.scalar(stmt)

    def create(
        self,
        db: Session,
        *,
        user_id: uuid.UUID,
        title: str,
        description: str | None,
        test_scope: str,
        status: str,
        consent_confirmed: bool,
        duration_minutes: int,
        started_at: datetime | None,
        expires_at: datetime | None,
    ) -> TestingSession:
        session = TestingSession(
            user_id=user_id,
            title=title,
            description=description,
            test_scope=test_scope,
            status=status,
            consent_confirmed=consent_confirmed,
            duration_minutes=duration_minutes,
            started_at=started_at,
            expires_at=expires_at,
        )
        db.add(session)
        db.flush()
        return session

    def count_active_for_user(self, db: Session, *, user_id: uuid.UUID) -> int:
        stmt = select(func.count(TestingSession.id)).where(
            TestingSession.user_id == user_id,
            TestingSession.is_deleted.is_(False),
            TestingSession.status == "ACTIVE",
        )
        return int(db.scalar(stmt) or 0)

    def find_due_expirations(
        self,
        db: Session,
        *,
        now: datetime,
        user_id: uuid.UUID | None = None,
    ) -> list[TestingSession]:
        stmt = select(TestingSession).where(
            TestingSession.is_deleted.is_(False),
            TestingSession.status.in_(("CREATED", "ACTIVE")),
            TestingSession.expires_at.is_not(None),
            TestingSession.expires_at <= now,
        )
        if user_id is not None:
            stmt = stmt.where(TestingSession.user_id == user_id)
        return list(db.scalars(stmt).all())

    def list_sessions(
        self,
        db: Session,
        *,
        user_id: uuid.UUID | None = None,
        search: str | None = None,
        status: str | None = None,
        session_type: str | None = None,
        date_from: datetime | None = None,
        date_to: datetime | None = None,
        sort_by: Literal["created_at", "started_at", "status"] = "created_at",
        sort_order: Literal["asc", "desc"] = "desc",
        page: int = 1,
        page_size: int = 20,
    ) -> tuple[list[TestingSession], int]:
        base_stmt = select(TestingSession).where(TestingSession.is_deleted.is_(False))

        if user_id is not None:
            base_stmt = base_stmt.where(TestingSession.user_id == user_id)

        if search:
            cleaned = search.strip().lower()
            if cleaned:
                pattern = f"%{_escape_like(cleaned)}%"
                base_stmt = base_stmt.where(
                    func.lower(TestingSession.title).like(pattern, escape="\\")
                    | func.lower(func.coalesce(TestingSession.description, "")).like(
                        pattern, escape="\\"
                    )
                )

        if status:
            base_stmt = base_stmt.where(TestingSession.status == status)

        if session_type:
            base_stmt = base_stmt.where(TestingSession.test_scope == session_type)

        if date_from is not None:
            base_stmt = base_stmt.where(TestingSession.created_at >= date_from)

        if date_to is not None:
            base_stmt = base_stmt.where(TestingSession.created_at <= date_to)

        total = int(
            db.scalar(select(func.count()).select_from(base_stmt.subquery())) or 0
        )

        sort_column_map = {
            "created_at": TestingSession.created_at,
            "started_at": TestingSession.started_at,
            "status": TestingSession.status,
        }
        sort_col = sort_column_map[sort_by]
        order_expr = sort_col.asc() if sort_order == "asc" else sort_col.desc()

        items_stmt = (
            base_stmt.order_by(order_expr, TestingSession.id.asc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        items = list(db.scalars(items_stmt).all())
        return items, total

