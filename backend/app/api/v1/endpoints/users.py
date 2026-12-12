import uuid
from typing import Literal

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.permissions import RoleName
from app.db.session import get_db
from app.dependencies.auth import (
    get_app_settings,
    require_admin,
    require_authenticated_user,
)
from app.models.user import User
from app.schemas.common import ErrorResponse, MessageResponse, PaginatedResponse
from app.schemas.user import (
    AccountStatusType,
    AdminUserUpdateRequest,
    ChangeEmailRequest,
    ConfirmEmailChangeRequest,
    RoleAssignRequest,
    RoleResponse,
    UserDetailResponse,
    UserProfileUpdateRequest,
)
from app.services.user_service import UserService
from app.utils.request_meta import extract_request_metadata

router = APIRouter()
user_service = UserService()


# ==============================================================================
# Self-Service Profile Management (/users/me)
# ==============================================================================


@router.get(
    "/me",
    response_model=UserDetailResponse,
    responses={
        status.HTTP_401_UNAUTHORIZED: {"model": ErrorResponse},
        status.HTTP_403_FORBIDDEN: {"model": ErrorResponse},
    },
    summary="Get own user profile",
)
def get_my_profile(
    current_user: User = Depends(require_authenticated_user),
) -> UserDetailResponse:
    """Return the authenticated user's profile without sensitive fields."""
    return user_service.get_my_profile(current_user)


@router.patch(
    "/me",
    response_model=UserDetailResponse,
    responses={
        status.HTTP_401_UNAUTHORIZED: {"model": ErrorResponse},
        status.HTTP_409_CONFLICT: {"model": ErrorResponse},
        status.HTTP_422_UNPROCESSABLE_CONTENT: {"model": ErrorResponse},
    },
    summary="Update own permitted profile fields",
)
def update_my_profile(
    payload: UserProfileUpdateRequest,
    request: Request,
    current_user: User = Depends(require_authenticated_user),
    db: Session = Depends(get_db),
) -> UserDetailResponse:
    """Update username or full_name for the authenticated user."""
    ip_address, user_agent, request_id = extract_request_metadata(request)
    return user_service.update_my_profile(
        db,
        user=current_user,
        payload=payload,
        ip_address=ip_address,
        user_agent=user_agent,
        request_id=request_id,
    )


@router.post(
    "/me/change-email",
    response_model=MessageResponse,
    responses={
        status.HTTP_401_UNAUTHORIZED: {"model": ErrorResponse},
        status.HTTP_409_CONFLICT: {"model": ErrorResponse},
        status.HTTP_422_UNPROCESSABLE_CONTENT: {"model": ErrorResponse},
        status.HTTP_429_TOO_MANY_REQUESTS: {"model": ErrorResponse},
    },
    summary="Request verified email address change",
)
def request_email_change(
    payload: ChangeEmailRequest,
    request: Request,
    current_user: User = Depends(require_authenticated_user),
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> MessageResponse:
    """Initiate a verified email change after validating current password."""
    ip_address, user_agent, request_id = extract_request_metadata(request)
    message, _raw_token = user_service.request_email_change(
        db,
        user=current_user,
        payload=payload,
        cfg=cfg,
        ip_address=ip_address,
        user_agent=user_agent,
        request_id=request_id,
    )
    return MessageResponse(message=message)


@router.post(
    "/me/change-email/confirm",
    response_model=UserDetailResponse,
    responses={
        status.HTTP_400_BAD_REQUEST: {"model": ErrorResponse},
        status.HTTP_401_UNAUTHORIZED: {"model": ErrorResponse},
        status.HTTP_409_CONFLICT: {"model": ErrorResponse},
    },
    summary="Confirm verified email address change",
)
def confirm_email_change(
    payload: ConfirmEmailChangeRequest,
    request: Request,
    current_user: User = Depends(require_authenticated_user),
    db: Session = Depends(get_db),
) -> UserDetailResponse:
    """Verify single-use email token and update the authenticated user's email."""
    ip_address, user_agent, request_id = extract_request_metadata(request)
    return user_service.confirm_email_change(
        db,
        user=current_user,
        raw_token=payload.token,
        ip_address=ip_address,
        user_agent=user_agent,
        request_id=request_id,
    )


# ==============================================================================
# Admin Role & User Management
# ==============================================================================


@router.get(
    "/roles",
    response_model=list[RoleResponse],
    responses={
        status.HTTP_401_UNAUTHORIZED: {"model": ErrorResponse},
        status.HTTP_403_FORBIDDEN: {"model": ErrorResponse},
    },
    summary="List available RBAC roles (Admin only)",
)
def list_roles(
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> list[RoleResponse]:
    """Return all configured RBAC roles."""
    return user_service.list_roles(db)


@router.get(
    "/",
    response_model=PaginatedResponse[UserDetailResponse],
    responses={
        status.HTTP_401_UNAUTHORIZED: {"model": ErrorResponse},
        status.HTTP_403_FORBIDDEN: {"model": ErrorResponse},
    },
    summary="List and filter users (Admin only)",
)
def list_users(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    search: str | None = Query(default=None, min_length=1, max_length=100),
    role: RoleName | None = Query(default=None),
    account_status: AccountStatusType | Literal["locked"] | None = Query(
        default=None, alias="status"
    ),
    sort_order: Literal["asc", "desc"] = Query(default="desc"),
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> PaginatedResponse[UserDetailResponse]:
    """Search, filter, sort, and paginate user accounts."""
    return user_service.list_users(
        db,
        search=search,
        role=role.value if role else None,
        account_status=account_status,
        sort_order=sort_order,
        page=page,
        page_size=page_size,
    )


@router.get(
    "/{user_id}",
    response_model=UserDetailResponse,
    responses={
        status.HTTP_401_UNAUTHORIZED: {"model": ErrorResponse},
        status.HTTP_403_FORBIDDEN: {"model": ErrorResponse},
        status.HTTP_404_NOT_FOUND: {"model": ErrorResponse},
    },
    summary="Get user details by ID (Admin only)",
)
def get_user(
    user_id: uuid.UUID,
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> UserDetailResponse:
    """Return user metadata for an authorized administrator."""
    return user_service.get_user_detail(db, user_id)


@router.patch(
    "/{user_id}",
    response_model=UserDetailResponse,
    responses={
        status.HTTP_401_UNAUTHORIZED: {"model": ErrorResponse},
        status.HTTP_403_FORBIDDEN: {"model": ErrorResponse},
        status.HTTP_404_NOT_FOUND: {"model": ErrorResponse},
        status.HTTP_409_CONFLICT: {"model": ErrorResponse},
    },
    summary="Update user status or metadata (Admin only)",
)
def admin_update_user(
    user_id: uuid.UUID,
    payload: AdminUserUpdateRequest,
    request: Request,
    admin_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> UserDetailResponse:
    """Update permitted administrative attributes and synchronize session revocation."""
    ip_address, user_agent, request_id = extract_request_metadata(request)
    return user_service.admin_update_user(
        db,
        admin_user=admin_user,
        target_user_id=user_id,
        payload=payload,
        ip_address=ip_address,
        user_agent=user_agent,
        request_id=request_id,
    )


@router.post(
    "/{user_id}/activate",
    response_model=UserDetailResponse,
    responses={
        status.HTTP_401_UNAUTHORIZED: {"model": ErrorResponse},
        status.HTTP_403_FORBIDDEN: {"model": ErrorResponse},
        status.HTTP_404_NOT_FOUND: {"model": ErrorResponse},
    },
    summary="Activate user account (Admin only)",
)
def activate_user(
    user_id: uuid.UUID,
    request: Request,
    admin_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> UserDetailResponse:
    """Activate an account and clear temporary lockouts."""
    ip_address, user_agent, request_id = extract_request_metadata(request)
    return user_service.activate_user(
        db,
        admin_user=admin_user,
        target_user_id=user_id,
        ip_address=ip_address,
        user_agent=user_agent,
        request_id=request_id,
    )


@router.post(
    "/{user_id}/deactivate",
    response_model=UserDetailResponse,
    responses={
        status.HTTP_401_UNAUTHORIZED: {"model": ErrorResponse},
        status.HTTP_403_FORBIDDEN: {"model": ErrorResponse},
        status.HTTP_404_NOT_FOUND: {"model": ErrorResponse},
        status.HTTP_409_CONFLICT: {"model": ErrorResponse},
    },
    summary="Deactivate user account and revoke sessions (Admin only)",
)
def deactivate_user(
    user_id: uuid.UUID,
    request: Request,
    admin_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> UserDetailResponse:
    """Deactivate an account (protecting the last active admin) and revoke all sessions."""
    ip_address, user_agent, request_id = extract_request_metadata(request)
    return user_service.deactivate_user(
        db,
        admin_user=admin_user,
        target_user_id=user_id,
        ip_address=ip_address,
        user_agent=user_agent,
        request_id=request_id,
    )


@router.post(
    "/{user_id}/revoke-sessions",
    response_model=MessageResponse,
    responses={
        status.HTTP_401_UNAUTHORIZED: {"model": ErrorResponse},
        status.HTTP_403_FORBIDDEN: {"model": ErrorResponse},
        status.HTTP_404_NOT_FOUND: {"model": ErrorResponse},
    },
    summary="Revoke all active sessions for a user (Admin only)",
)
def revoke_user_sessions(
    user_id: uuid.UUID,
    request: Request,
    admin_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> MessageResponse:
    """Revoke all refresh sessions and increment token_version for the target user."""
    ip_address, user_agent, request_id = extract_request_metadata(request)
    revoked_count = user_service.admin_revoke_sessions(
        db,
        admin_user=admin_user,
        target_user_id=user_id,
        ip_address=ip_address,
        user_agent=user_agent,
        request_id=request_id,
    )
    return MessageResponse(
        message=f"All active sessions revoked ({revoked_count} refresh sessions invalidated)."
    )


@router.post(
    "/{user_id}/roles",
    response_model=UserDetailResponse,
    responses={
        status.HTTP_401_UNAUTHORIZED: {"model": ErrorResponse},
        status.HTTP_403_FORBIDDEN: {"model": ErrorResponse},
        status.HTTP_404_NOT_FOUND: {"model": ErrorResponse},
        status.HTTP_409_CONFLICT: {"model": ErrorResponse},
    },
    summary="Assign RBAC role to user (Admin only)",
)
def assign_role(
    user_id: uuid.UUID,
    payload: RoleAssignRequest,
    request: Request,
    admin_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> UserDetailResponse:
    """Assign an RBAC role to a user and record an immutable audit event."""
    ip_address, user_agent, request_id = extract_request_metadata(request)
    return user_service.assign_role(
        db,
        admin_user=admin_user,
        target_user_id=user_id,
        role_name=payload.role_name,
        ip_address=ip_address,
        user_agent=user_agent,
        request_id=request_id,
    )


@router.delete(
    "/{user_id}/roles/{role_name}",
    response_model=UserDetailResponse,
    responses={
        status.HTTP_400_BAD_REQUEST: {"model": ErrorResponse},
        status.HTTP_401_UNAUTHORIZED: {"model": ErrorResponse},
        status.HTTP_403_FORBIDDEN: {"model": ErrorResponse},
        status.HTTP_404_NOT_FOUND: {"model": ErrorResponse},
        status.HTTP_409_CONFLICT: {"model": ErrorResponse},
    },
    summary="Remove RBAC role from user (Admin only)",
)
def remove_role(
    user_id: uuid.UUID,
    role_name: RoleName,
    request: Request,
    admin_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> UserDetailResponse:
    """Remove an RBAC role while protecting the last active administrator."""
    ip_address, user_agent, request_id = extract_request_metadata(request)
    return user_service.remove_role(
        db,
        admin_user=admin_user,
        target_user_id=user_id,
        role_name=role_name,
        ip_address=ip_address,
        user_agent=user_agent,
        request_id=request_id,
    )

