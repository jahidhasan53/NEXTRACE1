import uuid
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.session import get_db
from app.dependencies.auth import (
    get_app_settings,
    require_admin,
    require_authenticated_user,
)
from app.models.user import User
from app.schemas.common import ErrorResponse, MessageResponse, PaginatedResponse
from app.schemas.permission import (
    PermissionEventCreateRequest,
    PermissionEventResponse,
    PermissionEventType,
    PermissionType,
)
from app.schemas.session import (
    SessionCleanupResponse,
    SessionCreateRequest,
    SessionResponse,
    SessionStatus,
    SessionType,
    SessionUpdateRequest,
)
from app.services.permission_service import PermissionService
from app.services.session_service import SessionService
from app.utils.request_meta import extract_request_metadata

router = APIRouter()
session_service = SessionService()
permission_service = PermissionService()


@router.post(
    "/",
    response_model=SessionResponse,
    status_code=status.HTTP_201_CREATED,
    responses={
        status.HTTP_401_UNAUTHORIZED: {"model": ErrorResponse},
        status.HTTP_409_CONFLICT: {"model": ErrorResponse},
        status.HTTP_422_UNPROCESSABLE_CONTENT: {"model": ErrorResponse},
    },
    summary="Create a new testing session",
    description="Creates an ownership-bound consent-based testing session in CREATED (or ACTIVE if auto_start=true).",
)
def create_session(
    payload: SessionCreateRequest,
    request: Request,
    current_user: User = Depends(require_authenticated_user),
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> SessionResponse:
    ip_address, user_agent, request_id = extract_request_metadata(request)
    return session_service.create_session(
        db,
        current_user=current_user,
        payload=payload,
        cfg=cfg,
        ip_address=ip_address,
        user_agent=user_agent,
        request_id=request_id,
    )


@router.get(
    "/",
    response_model=PaginatedResponse[SessionResponse],
    responses={
        status.HTTP_401_UNAUTHORIZED: {"model": ErrorResponse},
        status.HTTP_403_FORBIDDEN: {"model": ErrorResponse},
    },
    summary="List testing sessions with filtering and pagination",
    description="Returns sessions owned by the authenticated user (or all/user-filtered sessions for ADMIN with explicit admin_purpose).",
)
def list_sessions(
    request: Request,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    search: str | None = Query(default=None, min_length=1, max_length=100),
    session_status: SessionStatus | None = Query(default=None, alias="status"),
    session_type: SessionType | None = Query(default=None),
    date_from: datetime | None = Query(default=None),
    date_to: datetime | None = Query(default=None),
    sort_by: Literal["created_at", "started_at", "status"] = Query(default="created_at"),
    sort_order: Literal["asc", "desc"] = Query(default="desc"),
    include_all: bool = Query(default=False),
    user_id: uuid.UUID | None = Query(default=None),
    admin_purpose: str | None = Query(default=None, max_length=255),
    current_user: User = Depends(require_authenticated_user),
    db: Session = Depends(get_db),
) -> PaginatedResponse[SessionResponse]:
    ip_address, user_agent, request_id = extract_request_metadata(request)
    return session_service.list_sessions(
        db,
        current_user=current_user,
        include_all=include_all,
        filter_user_id=user_id,
        admin_purpose=admin_purpose,
        search=search,
        session_status=session_status,
        session_type=session_type,
        date_from=date_from,
        date_to=date_to,
        sort_by=sort_by,
        sort_order=sort_order,
        page=page,
        page_size=page_size,
        ip_address=ip_address,
        user_agent=user_agent,
        request_id=request_id,
    )


@router.post(
    "/cleanup-expired",
    response_model=SessionCleanupResponse,
    responses={
        status.HTTP_401_UNAUTHORIZED: {"model": ErrorResponse},
        status.HTTP_403_FORBIDDEN: {"model": ErrorResponse},
    },
    summary="Expire overdue testing sessions (Admin only)",
)
def cleanup_expired_sessions(
    request: Request,
    admin_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> SessionCleanupResponse:
    ip_address, user_agent, request_id = extract_request_metadata(request)
    count = session_service.cleanup_expired_sessions(
        db,
        admin_user=admin_user,
        ip_address=ip_address,
        user_agent=user_agent,
        request_id=request_id,
    )
    return SessionCleanupResponse(expired_count=count)


@router.get(
    "/{session_id}",
    response_model=SessionResponse,
    responses={
        status.HTTP_401_UNAUTHORIZED: {"model": ErrorResponse},
        status.HTTP_403_FORBIDDEN: {"model": ErrorResponse},
        status.HTTP_404_NOT_FOUND: {"model": ErrorResponse},
    },
    summary="Get testing session details",
)
def get_session(
    session_id: uuid.UUID,
    request: Request,
    admin_purpose: str | None = Query(default=None, max_length=255),
    current_user: User = Depends(require_authenticated_user),
    db: Session = Depends(get_db),
) -> SessionResponse:
    ip_address, user_agent, request_id = extract_request_metadata(request)
    return session_service.get_session(
        db,
        session_id=session_id,
        current_user=current_user,
        admin_purpose=admin_purpose,
        ip_address=ip_address,
        user_agent=user_agent,
        request_id=request_id,
    )


@router.patch(
    "/{session_id}",
    response_model=SessionResponse,
    responses={
        status.HTTP_401_UNAUTHORIZED: {"model": ErrorResponse},
        status.HTTP_403_FORBIDDEN: {"model": ErrorResponse},
        status.HTTP_404_NOT_FOUND: {"model": ErrorResponse},
        status.HTTP_409_CONFLICT: {"model": ErrorResponse},
    },
    summary="Update or cancel a testing session",
)
def update_session(
    session_id: uuid.UUID,
    payload: SessionUpdateRequest,
    request: Request,
    current_user: User = Depends(require_authenticated_user),
    db: Session = Depends(get_db),
) -> SessionResponse:
    ip_address, user_agent, request_id = extract_request_metadata(request)
    return session_service.update_session(
        db,
        session_id=session_id,
        current_user=current_user,
        payload=payload,
        ip_address=ip_address,
        user_agent=user_agent,
        request_id=request_id,
    )


@router.post(
    "/{session_id}/start",
    response_model=SessionResponse,
    responses={
        status.HTTP_401_UNAUTHORIZED: {"model": ErrorResponse},
        status.HTTP_403_FORBIDDEN: {"model": ErrorResponse},
        status.HTTP_404_NOT_FOUND: {"model": ErrorResponse},
        status.HTTP_409_CONFLICT: {"model": ErrorResponse},
    },
    summary="Start a CREATED testing session",
)
def start_session(
    session_id: uuid.UUID,
    request: Request,
    current_user: User = Depends(require_authenticated_user),
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> SessionResponse:
    ip_address, user_agent, request_id = extract_request_metadata(request)
    return session_service.start_session(
        db,
        session_id=session_id,
        current_user=current_user,
        cfg=cfg,
        ip_address=ip_address,
        user_agent=user_agent,
        request_id=request_id,
    )


@router.post(
    "/{session_id}/end",
    response_model=SessionResponse,
    responses={
        status.HTTP_401_UNAUTHORIZED: {"model": ErrorResponse},
        status.HTTP_403_FORBIDDEN: {"model": ErrorResponse},
        status.HTTP_404_NOT_FOUND: {"model": ErrorResponse},
        status.HTTP_409_CONFLICT: {"model": ErrorResponse},
    },
    summary="Complete an ACTIVE testing session",
)
def end_session(
    session_id: uuid.UUID,
    request: Request,
    current_user: User = Depends(require_authenticated_user),
    db: Session = Depends(get_db),
) -> SessionResponse:
    ip_address, user_agent, request_id = extract_request_metadata(request)
    return session_service.end_session(
        db,
        session_id=session_id,
        current_user=current_user,
        ip_address=ip_address,
        user_agent=user_agent,
        request_id=request_id,
    )


@router.delete(
    "/{session_id}",
    response_model=MessageResponse,
    responses={
        status.HTTP_401_UNAUTHORIZED: {"model": ErrorResponse},
        status.HTTP_403_FORBIDDEN: {"model": ErrorResponse},
        status.HTTP_404_NOT_FOUND: {"model": ErrorResponse},
    },
    summary="Delete a testing session (soft delete preserving audit logs)",
)
def delete_session(
    session_id: uuid.UUID,
    request: Request,
    admin_purpose: str | None = Query(default=None, max_length=255),
    current_user: User = Depends(require_authenticated_user),
    db: Session = Depends(get_db),
) -> MessageResponse:
    ip_address, user_agent, request_id = extract_request_metadata(request)
    session_service.delete_session(
        db,
        session_id=session_id,
        current_user=current_user,
        admin_purpose=admin_purpose,
        ip_address=ip_address,
        user_agent=user_agent,
        request_id=request_id,
    )
    return MessageResponse(message="Testing session deleted successfully.")


@router.post(
    "/{session_id}/permission-events",
    response_model=PermissionEventResponse,
    status_code=status.HTTP_201_CREATED,
    responses={
        status.HTTP_401_UNAUTHORIZED: {"model": ErrorResponse},
        status.HTTP_403_FORBIDDEN: {"model": ErrorResponse},
        status.HTTP_404_NOT_FOUND: {"model": ErrorResponse},
        status.HTTP_409_CONFLICT: {"model": ErrorResponse},
        status.HTTP_422_UNPROCESSABLE_CONTENT: {"model": ErrorResponse},
        status.HTTP_429_TOO_MANY_REQUESTS: {"model": ErrorResponse},
    },
    summary="Record a consent-based Camera or GPS permission event",
    description=(
        "Records an explicit user-initiated permission test event for an ACTIVE owned session. "
        "Rejects raw camera media and precise GPS coordinates."
    ),
)
def record_session_permission_event(
    session_id: uuid.UUID,
    payload: PermissionEventCreateRequest,
    request: Request,
    current_user: User = Depends(require_authenticated_user),
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> PermissionEventResponse:
    ip_address, user_agent, request_id = extract_request_metadata(request)
    return permission_service.record_permission_event(
        db,
        session_id=session_id,
        current_user=current_user,
        payload=payload,
        cfg=cfg,
        ip_address=ip_address,
        user_agent=user_agent,
        request_id=request_id,
    )


@router.get(
    "/{session_id}/permission-events",
    response_model=PaginatedResponse[PermissionEventResponse],
    responses={
        status.HTTP_401_UNAUTHORIZED: {"model": ErrorResponse},
        status.HTTP_403_FORBIDDEN: {"model": ErrorResponse},
        status.HTTP_404_NOT_FOUND: {"model": ErrorResponse},
    },
    summary="List permission events for a testing session",
    description="Returns paginated permission test history for an owned session (or ADMIN with admin_purpose).",
)
def list_session_permission_events(
    session_id: uuid.UUID,
    request: Request,
    permission_type: PermissionType | None = Query(default=None),
    event_type: PermissionEventType | None = Query(default=None),
    admin_purpose: str | None = Query(default=None, max_length=255),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    current_user: User = Depends(require_authenticated_user),
    db: Session = Depends(get_db),
) -> PaginatedResponse[PermissionEventResponse]:
    ip_address, user_agent, request_id = extract_request_metadata(request)
    return permission_service.list_session_permission_events(
        db,
        session_id=session_id,
        current_user=current_user,
        permission_type=permission_type,
        event_type=event_type,
        admin_purpose=admin_purpose,
        page=page,
        page_size=page_size,
        ip_address=ip_address,
        user_agent=user_agent,
        request_id=request_id,
    )

