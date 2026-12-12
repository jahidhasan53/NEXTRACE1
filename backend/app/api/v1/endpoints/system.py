from fastapi import APIRouter, status
from fastapi.responses import JSONResponse

from app.core.config import settings
from app.db.session import check_database_health, engine
from app.schemas.common import ErrorResponse
from app.schemas.system import (
    SystemHealthResponse,
    SystemInfoResponse,
    SystemReadinessResponse,
)

router = APIRouter()


@router.get(
    "/health",
    response_model=SystemHealthResponse,
    summary="System liveness check",
    description="Verify that the NEXTRACE API process is running.",
)
def system_health() -> SystemHealthResponse:
    """Return service liveness metadata."""
    return SystemHealthResponse(
        status="ok",
        service=settings.APP_NAME,
        version=settings.APP_VERSION,
        environment=settings.ENVIRONMENT,
    )


@router.get(
    "/readiness",
    response_model=SystemReadinessResponse,
    responses={
        status.HTTP_503_SERVICE_UNAVAILABLE: {
            "model": SystemReadinessResponse,
            "description": "Database is not configured or unreachable.",
        }
    },
    summary="System readiness check",
    description="Verify database configuration and live connectivity.",
)
def system_readiness() -> SystemReadinessResponse | JSONResponse:
    """Return service readiness state without exposing connection strings."""
    configured = engine is not None
    connected = check_database_health() if configured else False
    payload = SystemReadinessResponse(
        status="ready" if connected else "degraded",
        database_configured=configured,
        database_connected=connected,
    )
    if not connected:
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content=payload.model_dump(mode="json"),
        )
    return payload


@router.get(
    "/info",
    response_model=SystemInfoResponse,
    responses={
        status.HTTP_429_TOO_MANY_REQUESTS: {
            "model": ErrorResponse,
            "description": "Rate limit exceeded.",
        }
    },
    summary="Platform metadata and consent policy",
    description="Return public non-sensitive platform configuration and ethical testing notice.",
)
def system_info() -> SystemInfoResponse:
    """Return public service metadata and consent policy summary."""
    return SystemInfoResponse(
        app_name=settings.APP_NAME,
        version=settings.APP_VERSION,
        environment=settings.ENVIRONMENT,
        api_prefix=settings.API_V1_PREFIX,
        data_retention_days=settings.DATA_RETENTION_DAYS,
        consent_policy=(
            "Explicit user consent via standard browser permissions is required "
            "for all camera and geolocation testing."
        ),
    )

