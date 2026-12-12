import uuid
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.dependencies.auth import require_admin
from app.models.user import User
from app.schemas.audit import (
    SecurityEventResponse,
    SecurityEventStatus,
    SecurityEventUpdateRequest,
    SecuritySeverity,
)
from app.schemas.common import ErrorResponse, PaginatedResponse
from app.services.audit_service import AuditAndSecurityService
from app.utils.request_meta import extract_request_metadata

router = APIRouter()
security_service = AuditAndSecurityService()


@router.get(
    "/events",
    response_model=PaginatedResponse[SecurityEventResponse],
    responses={
        status.HTTP_401_UNAUTHORIZED: {"model": ErrorResponse},
        status.HTTP_403_FORBIDDEN: {"model": ErrorResponse},
    },
    summary="List security monitoring events (Admin only)",
)
def list_security_events(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    category: str | None = Query(default=None, min_length=1, max_length=50),
    severity: SecuritySeverity | None = Query(default=None),
    event_status: SecurityEventStatus | None = Query(default=None, alias="status"),
    user_id: uuid.UUID | None = Query(default=None),
    date_from: datetime | None = Query(default=None),
    date_to: datetime | None = Query(default=None),
    sort_order: Literal["asc", "desc"] = Query(default="desc"),
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> PaginatedResponse[SecurityEventResponse]:
    return security_service.list_security_events(
        db,
        category=category,
        severity=severity,
        event_status=event_status,
        user_id=user_id,
        date_from=date_from,
        date_to=date_to,
        sort_order=sort_order,
        page=page,
        page_size=page_size,
    )


@router.get(
    "/events/{event_id}",
    response_model=SecurityEventResponse,
    responses={
        status.HTTP_401_UNAUTHORIZED: {"model": ErrorResponse},
        status.HTTP_403_FORBIDDEN: {"model": ErrorResponse},
        status.HTTP_404_NOT_FOUND: {"model": ErrorResponse},
    },
    summary="Get security event details (Admin only)",
)
def get_security_event(
    event_id: uuid.UUID,
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> SecurityEventResponse:
    return security_service.get_security_event(db, event_id=event_id)


@router.patch(
    "/events/{event_id}",
    response_model=SecurityEventResponse,
    responses={
        status.HTTP_401_UNAUTHORIZED: {"model": ErrorResponse},
        status.HTTP_403_FORBIDDEN: {"model": ErrorResponse},
        status.HTTP_404_NOT_FOUND: {"model": ErrorResponse},
    },
    summary="Update security event triage status (Admin only)",
)
def update_security_event(
    event_id: uuid.UUID,
    payload: SecurityEventUpdateRequest,
    request: Request,
    admin_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> SecurityEventResponse:
    ip_address, user_agent, request_id = extract_request_metadata(request)
    return security_service.update_security_event(
        db,
        event_id=event_id,
        admin_user=admin_user,
        payload=payload,
        ip_address=ip_address,
        user_agent=user_agent,
        request_id=request_id,
    )

