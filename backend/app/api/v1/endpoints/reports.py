import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.dependencies.auth import require_admin, require_authenticated_user
from app.models.user import User
from app.schemas.common import ErrorResponse
from app.schemas.report import (
    PlatformSummaryReportResponse,
    SecurityReportResponse,
    SessionReportResponse,
)
from app.services.report_service import ReportService

router = APIRouter()
report_service = ReportService()


@router.get(
    "/summary",
    response_model=PlatformSummaryReportResponse,
    responses={
        status.HTTP_401_UNAUTHORIZED: {"model": ErrorResponse},
        status.HTTP_403_FORBIDDEN: {"model": ErrorResponse},
        status.HTTP_422_UNPROCESSABLE_CONTENT: {"model": ErrorResponse},
    },
    summary="Get platform or user summary report",
    description="Returns user-scoped metrics for standard users and full platform metrics for ADMIN.",
)
def get_summary_report(
    user_id: uuid.UUID | None = Query(default=None),
    date_from: datetime | None = Query(default=None),
    date_to: datetime | None = Query(default=None),
    current_user: User = Depends(require_authenticated_user),
    db: Session = Depends(get_db),
) -> PlatformSummaryReportResponse:
    return report_service.get_summary_report(
        db,
        current_user=current_user,
        requested_user_id=user_id,
        date_from=date_from,
        date_to=date_to,
    )


@router.get(
    "/sessions",
    response_model=SessionReportResponse,
    responses={
        status.HTTP_401_UNAUTHORIZED: {"model": ErrorResponse},
        status.HTTP_403_FORBIDDEN: {"model": ErrorResponse},
        status.HTTP_422_UNPROCESSABLE_CONTENT: {"model": ErrorResponse},
    },
    summary="Get testing sessions and permission testing statistics",
)
def get_sessions_report(
    user_id: uuid.UUID | None = Query(default=None),
    date_from: datetime | None = Query(default=None),
    date_to: datetime | None = Query(default=None),
    current_user: User = Depends(require_authenticated_user),
    db: Session = Depends(get_db),
) -> SessionReportResponse:
    return report_service.get_sessions_report(
        db,
        current_user=current_user,
        requested_user_id=user_id,
        date_from=date_from,
        date_to=date_to,
    )


@router.get(
    "/security",
    response_model=SecurityReportResponse,
    responses={
        status.HTTP_401_UNAUTHORIZED: {"model": ErrorResponse},
        status.HTTP_403_FORBIDDEN: {"model": ErrorResponse},
        status.HTTP_422_UNPROCESSABLE_CONTENT: {"model": ErrorResponse},
    },
    summary="Get security and audit summary report (Admin only)",
)
def get_security_report(
    date_from: datetime | None = Query(default=None),
    date_to: datetime | None = Query(default=None),
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> SecurityReportResponse:
    return report_service.get_security_report(
        db,
        date_from=date_from,
        date_to=date_to,
    )

