import math
import uuid
from datetime import datetime, timedelta, timezone
from typing import Literal

from fastapi import HTTPException, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.permissions import RoleName
from app.core.security import generate_secure_token, hash_token, verify_password
from app.middleware.rate_limit import rate_limiter
from app.models.user import User
from app.repositories.refresh_session_repository import RefreshSessionRepository
from app.repositories.user_repository import UserRepository
from app.schemas.common import PaginatedResponse
from app.schemas.user import (
    AdminUserUpdateRequest,
    ChangeEmailRequest,
    RoleResponse,
    UserDetailResponse,
    UserProfileUpdateRequest,
)
from app.services.audit_helper import ensure_utc, record_audit_event


class UserService:
    """Business logic for self-service profile and admin user/role management."""

    def __init__(
        self,
        *,
        user_repo: UserRepository | None = None,
        refresh_repo: RefreshSessionRepository | None = None,
    ) -> None:
        self.user_repo = user_repo or UserRepository()
        self.refresh_repo = refresh_repo or RefreshSessionRepository()

    def to_user_detail(self, user: User) -> UserDetailResponse:
        return UserDetailResponse(
            id=user.id,
            username=user.username,
            email=user.email,
            full_name=user.full_name,
            status=user.status,
            is_active=user.is_active,
            is_verified=user.is_verified,
            roles=self.user_repo.extract_role_names(user),
            last_login_at=user.last_login_at,
            password_changed_at=user.password_changed_at,
            created_at=user.created_at,
            updated_at=user.updated_at,
        )

    def get_my_profile(self, user: User) -> UserDetailResponse:
        return self.to_user_detail(user)

    def update_my_profile(
        self,
        db: Session,
        *,
        user: User,
        payload: UserProfileUpdateRequest,
        ip_address: str | None,
        user_agent: str | None,
        request_id: str | None,
    ) -> UserDetailResponse:
        """Update permitted profile fields for the authenticated user."""
        changed_fields: list[str] = []

        if "full_name" in payload.model_fields_set and payload.full_name != user.full_name:
            user.full_name = payload.full_name
            changed_fields.append("full_name")

        if (
            "username" in payload.model_fields_set
            and payload.username is not None
            and payload.username.lower() != user.username.lower()
        ):
            existing = self.user_repo.get_by_username(db, payload.username)
            if existing is not None and existing.id != user.id:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Username is already in use.",
                )
            user.username = payload.username
            changed_fields.append("username")

        if changed_fields:
            record_audit_event(
                db,
                actor=user,
                event_type="user.profile_updated",
                resource_type="user",
                resource_id=str(user.id),
                action="update",
                outcome="success",
                ip_address=ip_address,
                user_agent=user_agent,
                request_id=request_id,
                details={"changed_fields": changed_fields},
            )
            try:
                db.commit()
            except IntegrityError as exc:
                db.rollback()
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Username is already in use.",
                ) from exc

        refreshed = self.user_repo.get_by_id(db, user.id) or user
        return self.to_user_detail(refreshed)

    def request_email_change(
        self,
        db: Session,
        *,
        user: User,
        payload: ChangeEmailRequest,
        cfg: Settings,
        ip_address: str | None,
        user_agent: str | None,
        request_id: str | None,
    ) -> tuple[str, str]:
        """Initiate a verified email change after re-authenticating the user."""
        allowed, retry_after = rate_limiter.check(
            f"email_change:{user.id}",
            limit=cfg.RATE_LIMIT_LOGIN_PER_MINUTE,
            window_seconds=60,
        )
        if not allowed:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Too many email change attempts. Please try again later.",
                headers={"Retry-After": str(retry_after)},
            )

        if not verify_password(payload.current_password, user.password_hash):
            record_audit_event(
                db,
                actor=user,
                event_type="user.email_change_requested",
                resource_type="user",
                resource_id=str(user.id),
                action="request_email_change",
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

        new_email = str(payload.new_email).strip().lower()
        if new_email == user.email.lower():
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="New email address must differ from your current email.",
            )

        existing = self.user_repo.get_by_email(db, new_email)
        if existing is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Email address is already registered.",
            )

        raw_token = generate_secure_token(32)
        expires_at = datetime.now(timezone.utc) + timedelta(
            minutes=cfg.PASSWORD_RESET_TOKEN_EXPIRE_MINUTES
        )
        self.user_repo.create_email_change_token(
            db,
            user_id=user.id,
            new_email=new_email,
            token_hash=hash_token(raw_token),
            expires_at=expires_at,
            requested_ip=ip_address,
        )
        record_audit_event(
            db,
            actor=user,
            event_type="user.email_change_requested",
            resource_type="user",
            resource_id=str(user.id),
            action="request_email_change",
            outcome="success",
            ip_address=ip_address,
            user_agent=user_agent,
            request_id=request_id,
        )
        db.commit()
        return (
            "Email verification instructions have been prepared for your new email address.",
            raw_token,
        )

    def confirm_email_change(
        self,
        db: Session,
        *,
        user: User,
        raw_token: str,
        ip_address: str | None,
        user_agent: str | None,
        request_id: str | None,
    ) -> UserDetailResponse:
        """Complete a verified email change using a single-use token."""
        now = datetime.now(timezone.utc)
        record = self.user_repo.get_email_change_token_by_hash(db, hash_token(raw_token))
        if (
            record is None
            or record.user_id != user.id
            or record.used_at is not None
            or ensure_utc(record.expires_at) <= now
        ):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid or expired email verification token.",
            )

        existing = self.user_repo.get_by_email(db, record.new_email)
        if existing is not None and existing.id != user.id:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Email address is already registered.",
            )

        if not self.user_repo.mark_email_change_token_used(
            db, token_id=record.id, now=now
        ):
            db.rollback()
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid or expired email verification token.",
            )

        user.email = record.new_email
        user.is_verified = True
        record_audit_event(
            db,
            actor=user,
            event_type="user.email_changed",
            resource_type="user",
            resource_id=str(user.id),
            action="confirm_email_change",
            outcome="success",
            ip_address=ip_address,
            user_agent=user_agent,
            request_id=request_id,
        )
        try:
            db.commit()
        except IntegrityError as exc:
            db.rollback()
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Email address is already registered.",
            ) from exc

        refreshed = self.user_repo.get_by_id(db, user.id) or user
        return self.to_user_detail(refreshed)

    def list_users(
        self,
        db: Session,
        *,
        search: str | None,
        role: str | None,
        account_status: str | None,
        sort_order: Literal["asc", "desc"],
        page: int,
        page_size: int,
    ) -> PaginatedResponse[UserDetailResponse]:
        items, total = self.user_repo.list_users(
            db,
            search=search,
            role=role,
            status=account_status,
            sort_order=sort_order,
            page=page,
            page_size=page_size,
        )
        total_pages = math.ceil(total / page_size) if total > 0 else 0
        return PaginatedResponse(
            items=[self.to_user_detail(u) for u in items],
            total=total,
            page=page,
            page_size=page_size,
            total_pages=total_pages,
        )

    def get_user_or_404(self, db: Session, user_id: uuid.UUID) -> User:
        user = self.user_repo.get_by_id(db, user_id)
        if user is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="User not found.",
            )
        return user

    def get_user_detail(self, db: Session, user_id: uuid.UUID) -> UserDetailResponse:
        return self.to_user_detail(self.get_user_or_404(db, user_id))

    def _assert_not_last_active_admin(self, db: Session, target: User) -> None:
        target_roles = set(self.user_repo.extract_role_names(target))
        if (
            RoleName.ADMIN.value in target_roles
            and target.is_active
            and target.status == "active"
            and self.user_repo.count_active_admins(db, exclude_user_id=target.id) == 0
        ):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Cannot deactivate or demote the last active administrator.",
            )

    def admin_update_user(
        self,
        db: Session,
        *,
        admin_user: User,
        target_user_id: uuid.UUID,
        payload: AdminUserUpdateRequest,
        ip_address: str | None,
        user_agent: str | None,
        request_id: str | None,
    ) -> UserDetailResponse:
        target = self.get_user_or_404(db, target_user_id)
        now = datetime.now(timezone.utc)
        changed_fields: list[str] = []

        if "full_name" in payload.model_fields_set and payload.full_name != target.full_name:
            target.full_name = payload.full_name
            changed_fields.append("full_name")

        if "is_verified" in payload.model_fields_set and payload.is_verified is not None:
            if payload.is_verified != target.is_verified:
                target.is_verified = payload.is_verified
                changed_fields.append("is_verified")

        if payload.status is not None and payload.status != target.status:
            if payload.status != "active":
                self._assert_not_last_active_admin(db, target)
                target.status = payload.status
                target.is_active = False
                target.token_version += 1
                self.refresh_repo.revoke_all_for_user(
                    db,
                    user_id=target.id,
                    reason=f"status_{payload.status}",
                    now=now,
                )
            else:
                target.status = "active"
                target.is_active = True
                target.failed_login_attempts = 0
                target.locked_until = None
            changed_fields.append("status")

        if changed_fields:
            record_audit_event(
                db,
                actor=admin_user,
                event_type="user.admin_updated",
                resource_type="user",
                resource_id=str(target.id),
                action="admin_update",
                outcome="success",
                ip_address=ip_address,
                user_agent=user_agent,
                request_id=request_id,
                details={"changed_fields": changed_fields, "new_status": target.status},
            )
            db.commit()

        refreshed = self.user_repo.get_by_id(db, target.id) or target
        return self.to_user_detail(refreshed)

    def activate_user(
        self,
        db: Session,
        *,
        admin_user: User,
        target_user_id: uuid.UUID,
        ip_address: str | None,
        user_agent: str | None,
        request_id: str | None,
    ) -> UserDetailResponse:
        target = self.get_user_or_404(db, target_user_id)
        target.status = "active"
        target.is_active = True
        target.failed_login_attempts = 0
        target.locked_until = None

        record_audit_event(
            db,
            actor=admin_user,
            event_type="user.activated",
            resource_type="user",
            resource_id=str(target.id),
            action="activate",
            outcome="success",
            ip_address=ip_address,
            user_agent=user_agent,
            request_id=request_id,
        )
        db.commit()
        db.expire(target, ["user_roles"])
        refreshed = self.user_repo.get_by_id(db, target.id) or target
        return self.to_user_detail(refreshed)

    def deactivate_user(
        self,
        db: Session,
        *,
        admin_user: User,
        target_user_id: uuid.UUID,
        ip_address: str | None,
        user_agent: str | None,
        request_id: str | None,
    ) -> UserDetailResponse:
        target = self.get_user_or_404(db, target_user_id)
        self._assert_not_last_active_admin(db, target)

        now = datetime.now(timezone.utc)
        target.status = "inactive"
        target.is_active = False
        target.token_version += 1

        revoked_count = self.refresh_repo.revoke_all_for_user(
            db,
            user_id=target.id,
            reason="account_deactivated",
            now=now,
        )
        record_audit_event(
            db,
            actor=admin_user,
            event_type="user.deactivated",
            resource_type="user",
            resource_id=str(target.id),
            action="deactivate",
            outcome="success",
            ip_address=ip_address,
            user_agent=user_agent,
            request_id=request_id,
            details={"revoked_sessions": revoked_count},
        )
        db.commit()
        db.expire(target, ["user_roles"])
        refreshed = self.user_repo.get_by_id(db, target.id) or target
        return self.to_user_detail(refreshed)

    def admin_revoke_sessions(
        self,
        db: Session,
        *,
        admin_user: User,
        target_user_id: uuid.UUID,
        ip_address: str | None,
        user_agent: str | None,
        request_id: str | None,
    ) -> int:
        target = self.get_user_or_404(db, target_user_id)
        now = datetime.now(timezone.utc)
        target.token_version += 1
        revoked_count = self.refresh_repo.revoke_all_for_user(
            db,
            user_id=target.id,
            reason="admin_revoked",
            now=now,
        )
        record_audit_event(
            db,
            actor=admin_user,
            event_type="user.sessions_revoked",
            resource_type="user",
            resource_id=str(target.id),
            action="revoke_sessions",
            outcome="success",
            ip_address=ip_address,
            user_agent=user_agent,
            request_id=request_id,
            details={"revoked_sessions": revoked_count},
        )
        db.commit()
        return revoked_count

    def list_roles(self, db: Session) -> list[RoleResponse]:
        return [RoleResponse.model_validate(role) for role in self.user_repo.list_roles(db)]

    def assign_role(
        self,
        db: Session,
        *,
        admin_user: User,
        target_user_id: uuid.UUID,
        role_name: RoleName,
        ip_address: str | None,
        user_agent: str | None,
        request_id: str | None,
    ) -> UserDetailResponse:
        target = self.get_user_or_404(db, target_user_id)
        role = self.user_repo.get_role_by_name(db, role_name.value)
        if role is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Role '{role_name.value}' not found.",
            )

        existing = self.user_repo.get_user_role_link(
            db, user_id=target.id, role_id=role.id
        )
        if existing is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"User already has role '{role_name.value}'.",
            )

        self.user_repo.assign_role(
            db,
            user_id=target.id,
            role_id=role.id,
            assigned_by=admin_user.id,
        )
        record_audit_event(
            db,
            actor=admin_user,
            event_type="user.role_assigned",
            resource_type="user",
            resource_id=str(target.id),
            action="assign_role",
            outcome="success",
            ip_address=ip_address,
            user_agent=user_agent,
            request_id=request_id,
            details={"role": role_name.value},
        )
        db.commit()
        db.expire(target, ["user_roles"])
        refreshed = self.user_repo.get_by_id(db, target.id) or target
        return self.to_user_detail(refreshed)

    def remove_role(
        self,
        db: Session,
        *,
        admin_user: User,
        target_user_id: uuid.UUID,
        role_name: RoleName,
        ip_address: str | None,
        user_agent: str | None,
        request_id: str | None,
    ) -> UserDetailResponse:
        target = self.get_user_or_404(db, target_user_id)
        role = self.user_repo.get_role_by_name(db, role_name.value)
        if role is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Role '{role_name.value}' not found.",
            )

        link = self.user_repo.get_user_role_link(
            db, user_id=target.id, role_id=role.id
        )
        if link is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"User does not hold role '{role_name.value}'.",
            )

        if role_name == RoleName.ADMIN:
            self._assert_not_last_active_admin(db, target)

        current_roles = self.user_repo.extract_role_names(target)
        if len(current_roles) <= 1:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="User must retain at least one assigned role.",
            )

        self.user_repo.remove_role(db, link=link)
        # Invalidate access tokens so removed role privileges take effect immediately
        target.token_version += 1
        record_audit_event(
            db,
            actor=admin_user,
            event_type="user.role_removed",
            resource_type="user",
            resource_id=str(target.id),
            action="remove_role",
            outcome="success",
            ip_address=ip_address,
            user_agent=user_agent,
            request_id=request_id,
            details={"role": role_name.value},
        )
        db.commit()
        db.expire(target, ["user_roles"])
        refreshed = self.user_repo.get_by_id(db, target.id) or target
        return self.to_user_detail(refreshed)

