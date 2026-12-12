import uuid
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.dependencies.auth import require_authenticated_user
from app.models.user import User
from app.schemas.audit import AuditLogResponse, AuditOutcome
from app.schemas.common import ErrorResponse, PaginatedResponse
from app.services.audit_service import AuditAndSecurityService

router = APIRouter()
audit_service = AuditAndSecurityService()


@router.get(
    "/",
    response_model=PaginatedResponse[AuditLogResponse],
    responses={
        status.HTTP_401_UNAUTHORIZED: {"model": ErrorResponse},
        status.HTTP_403_FORBIDDEN: {"model": ErrorResponse},
    },
    summary="List immutable audit log records",
    description="Admins may view and filter all audit events; standard users may view only their own events.",
)
def list_audit_logs(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    actor_user_id: uuid.UUID | None = Query(default=None),
    event_type: str | None = Query(default=None, min_length=1, max_length=80),
    resource_type: str | None = Query(default=None, min_length=1, max_length=50),
    outcome: AuditOutcome | None = Query(default=None),
    request_id: str | None = Query(default=None, min_length=1, max_length=64),
    search: str | None = Query(default=None, min_length=1, max_length=100),
    date_from: datetime | None = Query(default=None),
    date_to: datetime | None = Query(default=None),
    sort_order: Literal["asc", "desc"] = Query(default="desc"),
    current_user: User = Depends(require_authenticated_user),
    db: Session = Depends(get_db),
) -> PaginatedResponse[AuditLogResponse]:
    return audit_service.list_audit_logs(
        db,
        current_user=current_user,
        filter_actor_user_id=actor_user_id,
        event_type=event_type,
        resource_type=resource_type,
        outcome=outcome,
        request_id=request_id,
        search=search,
        date_from=date_from,
        date_to=date_to,
        sort_order=sort_order,
        page=page,
        page_size=page_size,
    )


@router.get(
    "/{log_id}",
    response_model=AuditLogResponse,
    responses={
        status.HTTP_401_UNAUTHORIZED: {"model": ErrorResponse},
        status.HTTP_403_FORBIDDEN: {"model": ErrorResponse},
        status.HTTP_404_NOT_FOUND: {"model": ErrorResponse},
    },
    summary="Get a single immutable audit log record",
)
def get_audit_log(
    log_id: uuid.UUID,
    current_user: User = Depends(require_authenticated_user),
    db: Session = Depends(get_db),
) -> AuditLogResponse:
    return audit_service.get_audit_log(
        db,
        log_id=log_id,
        current_user=current_user,
    )

