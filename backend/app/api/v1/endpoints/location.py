import uuid

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.session import get_db
from app.dependencies.auth import get_app_settings, require_authenticated_user
from app.models.user import User
from app.schemas.common import ErrorResponse
from app.schemas.permission import (
    LocationClearResponse,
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
    summary="Record explicit GPS permission event",
    description="Records consent-based Geolocation permission status without storing exact GPS coordinates.",
)
def record_location_permission_event(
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
            permission_type="GPS",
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
    summary="Get latest GPS permission status",
)
def get_location_status(
    session_id: uuid.UUID | None = Query(default=None),
    current_user: User = Depends(require_authenticated_user),
    db: Session = Depends(get_db),
) -> PermissionStatusSummaryResponse:
    return permission_service.get_latest_status(
        db,
        current_user=current_user,
        permission_type="GPS",
        session_id=session_id,
    )


@router.post(
    "/clear",
    response_model=LocationClearResponse,
    responses={
        status.HTTP_401_UNAUTHORIZED: {"model": ErrorResponse},
        status.HTTP_403_FORBIDDEN: {"model": ErrorResponse},
        status.HTTP_404_NOT_FOUND: {"model": ErrorResponse},
        status.HTTP_409_CONFLICT: {"model": ErrorResponse},
    },
    summary="Clear GPS permission test metadata",
)
def clear_location_metadata(
    payload: PermissionStopOrClearRequest,
    request: Request,
    current_user: User = Depends(require_authenticated_user),
    db: Session = Depends(get_db),
    cfg: Settings = Depends(get_app_settings),
) -> LocationClearResponse:
    ip_address, user_agent, request_id = extract_request_metadata(request)
    cleared_count = permission_service.clear_location_data(
        db,
        session_id=payload.session_id,
        current_user=current_user,
        client_event_id=payload.client_event_id,
        cfg=cfg,
        ip_address=ip_address,
        user_agent=user_agent,
        request_id=request_id,
    )
    return LocationClearResponse(
        cleared_events=cleared_count,
        message="Location permission test metadata cleared successfully.",
    )

