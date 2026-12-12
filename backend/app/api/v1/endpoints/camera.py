import uuid

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.session import get_db
from app.dependencies.auth import get_app_settings, require_authenticated_user
from app.models.user import User
from app.schemas.common import ErrorResponse
from app.schemas.permission import (
    PermissionEventCreateRequest,
    PermissionEventResponse,
    PermissionStatusSummaryResponse,
    PermissionStopOrClearRequest,
    ScopedPermissionEventRequest,
)
from app.services.permission_service import PermissionService
from app.utils.request_meta import extract_request_metadata

router = APIRouter()
permission_service = PermissionService()


@router.post(
    "/permission-event",
    response_model=PermissionEventResponse,
    status_code=status.HTTP_201_CREATED,
    responses={
        status.HTTP_401_UNAUTHORIZED: {"model": ErrorResponse},
        status.HTTP_403_FORBIDDEN: {"model": ErrorResponse},
        status.HTTP_404_NOT_FOUND: {"model": ErrorResponse},
        status.HTTP_409_CONFLICT: {"model": ErrorResponse},
        status.HTTP_422_UNPROCESSABLE_CONTENT: {"model": ErrorResponse},
    },
    summary="Record explicit camera permission event",
    description="Records browser camera permission state metadata without accepting images or covert capture.",
)
def record_camera_permission_event(
    payload: ScopedPermissionEventRequest,
    request: Request,
    current_user: User = Depends(require_authenticated_user),
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> PermissionEventResponse:
    ip_address, user_agent, request_id = extract_request_metadata(request)
    return permission_service.record_permission_event(
        db,
        session_id=payload.session_id,
        current_user=current_user,
        payload=PermissionEventCreateRequest(
            permission_type="CAMERA",
            event_type=payload.event_type,
            consent_given=payload.consent_given,
            user_initiated=payload.user_initiated,
            client_event_id=payload.client_event_id,
            event_metadata=payload.event_metadata,
        ),
        cfg=cfg,
        ip_address=ip_address,
        user_agent=user_agent,
        request_id=request_id,
    )


@router.get(
    "/status",
    response_model=PermissionStatusSummaryResponse,
    responses={
        status.HTTP_401_UNAUTHORIZED: {"model": ErrorResponse},
        status.HTTP_403_FORBIDDEN: {"model": ErrorResponse},
        status.HTTP_404_NOT_FOUND: {"model": ErrorResponse},
    },
    summary="Get latest camera permission status",
)
def get_camera_status(
    session_id: uuid.UUID | None = Query(default=None),
    current_user: User = Depends(require_authenticated_user),
    db: Session = Depends(get_db),
) -> PermissionStatusSummaryResponse:
    return permission_service.get_latest_status(
        db,
        current_user=current_user,
        permission_type="CAMERA",
        session_id=session_id,
    )


@router.post(
    "/stop",
    response_model=PermissionEventResponse,
    responses={
        status.HTTP_401_UNAUTHORIZED: {"model": ErrorResponse},
        status.HTTP_403_FORBIDDEN: {"model": ErrorResponse},
        status.HTTP_404_NOT_FOUND: {"model": ErrorResponse},
        status.HTTP_409_CONFLICT: {"model": ErrorResponse},
    },
    summary="Record user-initiated camera stop action",
)
def stop_camera_test(
    payload: PermissionStopOrClearRequest,
    request: Request,
    current_user: User = Depends(require_authenticated_user),
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> PermissionEventResponse:
    ip_address, user_agent, request_id = extract_request_metadata(request)
    return permission_service.record_permission_event(
        db,
        session_id=payload.session_id,
        current_user=current_user,
        payload=PermissionEventCreateRequest(
            permission_type="CAMERA",
            event_type="STOPPED",
            consent_given=True,
            user_initiated=True,
            client_event_id=payload.client_event_id,
            event_metadata={"track_stopped": True, "browser_api": "MediaDevices"},
        ),
        cfg=cfg,
        ip_address=ip_address,
        user_agent=user_agent,
        request_id=request_id,
    )

