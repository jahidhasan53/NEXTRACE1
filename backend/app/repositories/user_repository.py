import uuid
from datetime import datetime, timezone
from typing import Literal

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session, selectinload

from app.core.permissions import RoleName
from app.models.email_change_token import EmailChangeToken
from app.models.role import Role, UserRole
from app.models.user import User


def _escape_like(term: str) -> str:
    """Escape SQL LIKE wildcards so user search strings are matched literally."""
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


class UserRepository:
    """Data access layer for User, RBAC Role, and email verification tokens."""

    def get_by_id(self, db: Session, user_id: uuid.UUID) -> User | None:
        stmt = (
            select(User)
            .options(selectinload(User.user_roles).selectinload(UserRole.role))
            .where(User.id == user_id)
            .execution_options(populate_existing=True)
        )
        return db.scalar(stmt)

    def get_by_email(self, db: Session, email: str) -> User | None:
        normalized = email.strip().lower()
        stmt = (
            select(User)
            .options(selectinload(User.user_roles).selectinload(UserRole.role))
            .where(func.lower(User.email) == normalized)
        )
        return db.scalar(stmt)

    def get_by_username(self, db: Session, username: str) -> User | None:
        normalized = username.strip().lower()
        stmt = (
            select(User)
            .options(selectinload(User.user_roles).selectinload(UserRole.role))
            .where(func.lower(User.username) == normalized)
        )
        return db.scalar(stmt)

    def get_by_identifier(self, db: Session, identifier: str) -> User | None:
        normalized = identifier.strip().lower()
        stmt = (
            select(User)
            .options(selectinload(User.user_roles).selectinload(UserRole.role))
            .where(
                (func.lower(User.email) == normalized)
                | (func.lower(User.username) == normalized)
            )
        )
        return db.scalar(stmt)

    def list_users(
        self,
        db: Session,
        *,
        search: str | None = None,
        role: str | None = None,
        status: str | None = None,
        sort_order: Literal["asc", "desc"] = "desc",
        page: int = 1,
        page_size: int = 20,
    ) -> tuple[list[User], int]:
        """List users with safe search, role/status filtering, sorting, and pagination."""
        base_stmt = select(User)

        if search:
            cleaned = search.strip().lower()
            if cleaned:
                pattern = f"%{_escape_like(cleaned)}%"
                base_stmt = base_stmt.where(
                    func.lower(User.username).like(pattern, escape="\\")
                    | func.lower(User.email).like(pattern, escape="\\")
                )

        if status:
            base_stmt = base_stmt.where(User.status == status)

        if role:
            role_exists = (
                select(UserRole.id)
                .join(Role, Role.id == UserRole.role_id)
                .where(UserRole.user_id == User.id, Role.name == role)
                .exists()
            )
            base_stmt = base_stmt.where(role_exists)

        total = int(
            db.scalar(select(func.count()).select_from(base_stmt.subquery())) or 0
        )

        order_col = User.created_at.asc() if sort_order == "asc" else User.created_at.desc()
        items_stmt = (
            base_stmt.options(selectinload(User.user_roles).selectinload(UserRole.role))
            .order_by(order_col, User.id.asc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        items = list(db.scalars(items_stmt).all())
        return items, total

    def get_role_by_name(self, db: Session, role_name: str) -> Role | None:
        return db.scalar(select(Role).where(Role.name == role_name))

    def list_roles(self, db: Session) -> list[Role]:
        return list(db.scalars(select(Role).order_by(Role.name.asc())).all())

    def count_active_admins(
        self,
        db: Session,
        *,
        exclude_user_id: uuid.UUID | None = None,
    ) -> int:
        """Count active ADMIN users, optionally excluding a target user ID."""
        stmt = (
            select(func.count(func.distinct(User.id)))
            .join(UserRole, UserRole.user_id == User.id)
            .join(Role, Role.id == UserRole.role_id)
            .where(
                Role.name == RoleName.ADMIN.value,
                User.is_active.is_(True),
                User.status == "active",
            )
        )
        if exclude_user_id is not None:
            stmt = stmt.where(User.id != exclude_user_id)
        return int(db.scalar(stmt) or 0)

    def ensure_default_user_role(self, db: Session) -> Role:
        role = self.get_role_by_name(db, RoleName.USER.value)
        if role is None:
            role = Role(
                name=RoleName.USER.value,
                description="Standard authenticated user for consent-based security testing.",
                is_system=True,
            )
            db.add(role)
            db.flush()
        return role

    def create_user(
        self,
        db: Session,
        *,
        username: str,
        email: str,
        password_hash: str,
        full_name: str | None = None,
    ) -> User:
        default_role = self.ensure_default_user_role(db)
        user = User(
            username=username.strip(),
            email=email.strip().lower(),
            full_name=full_name.strip() if full_name else None,
            password_hash=password_hash,
            status="active",
            is_active=True,
            is_verified=False,
            password_changed_at=datetime.now(timezone.utc),
        )
        db.add(user)
        db.flush()

        db.add(UserRole(user_id=user.id, role_id=default_role.id))
        db.flush()
        return self.get_by_id(db, user.id) or user

    def get_user_role_link(
        self, db: Session, *, user_id: uuid.UUID, role_id: uuid.UUID
    ) -> UserRole | None:
        return db.scalar(
            select(UserRole).where(
                UserRole.user_id == user_id,
                UserRole.role_id == role_id,
            )
        )

    def assign_role(
        self,
        db: Session,
        *,
        user_id: uuid.UUID,
        role_id: uuid.UUID,
        assigned_by: uuid.UUID | None,
    ) -> UserRole:
        link = UserRole(
            user_id=user_id,
            role_id=role_id,
            assigned_by=assigned_by,
        )
        db.add(link)
        db.flush()
        return link

    def remove_role(
        self,
        db: Session,
        *,
        link: UserRole,
    ) -> None:
        db.delete(link)
        db.flush()

    def create_email_change_token(
        self,
        db: Session,
        *,
        user_id: uuid.UUID,
        new_email: str,
        token_hash: str,
        expires_at: datetime,
        requested_ip: str | None,
    ) -> EmailChangeToken:
        record = EmailChangeToken(
            user_id=user_id,
            new_email=new_email.strip().lower(),
            token_hash=token_hash,
            expires_at=expires_at,
            requested_ip=requested_ip,
        )
        db.add(record)
        db.flush()
        return record

    def get_email_change_token_by_hash(
        self, db: Session, token_hash: str
    ) -> EmailChangeToken | None:
        return db.scalar(
            select(EmailChangeToken).where(EmailChangeToken.token_hash == token_hash)
        )

    def mark_email_change_token_used(
        self,
        db: Session,
        *,
        token_id: uuid.UUID,
        now: datetime,
    ) -> bool:
        stmt = (
            update(EmailChangeToken)
            .where(
                EmailChangeToken.id == token_id,
                EmailChangeToken.used_at.is_(None),
            )
            .values(used_at=now, updated_at=now)
        )
        return int(db.execute(stmt).rowcount or 0) == 1

    @staticmethod
    def extract_role_names(user: User) -> list[str]:
        return sorted({link.role.name for link in user.user_roles if link.role is not None})
