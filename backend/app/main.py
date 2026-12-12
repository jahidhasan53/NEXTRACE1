from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.openapi.utils import get_openapi

from app.api.v1.router import api_router
from app.core.config import Settings, settings
from app.core.logging import configure_logging, get_logger
from app.db.session import dispose_engine
from app.middleware.exception_handlers import register_exception_handlers
from app.middleware.rate_limit import RateLimitMiddleware, rate_limiter
from app.middleware.security import (
    RequestContextMiddleware,
    RequestSizeLimitMiddleware,
    SecurityHeadersMiddleware,
)
from app.schemas.common import ErrorResponse
from app.web.diagnostic import router as diagnostic_router

logger = get_logger(__name__)

_OPENAPI_TAGS = [
    {"name": "Health", "description": "Basic API liveness check."},
    {"name": "System", "description": "System readiness, metadata, and consent policy."},
    {
        "name": "Authentication",
        "description": "Argon2id authentication, JWT lifecycle, rotating refresh sessions, and CSRF protection.",
    },
    {
        "name": "Users",
        "description": "Self-service user profiles, verified email updates, and admin user/role management.",
    },
    {
        "name": "Testing Sessions",
        "description": "Consent-based testing session lifecycle, limits, expiration, and ownership-enforced history.",
    },
    {
        "name": "Camera Permission",
        "description": "Transparent, user-initiated MediaDevices camera permission testing (no covert capture).",
    },
    {
        "name": "Location Permission",
        "description": "Consent-based Geolocation permission testing without precise coordinate storage.",
    },
    {
        "name": "Audit Logs",
        "description": "Immutable application-level audit log inspection.",
    },
    {
        "name": "Security Events",
        "description": "Admin-only security event monitoring and triage.",
    },
    {
        "name": "Reports",
        "description": "User-scoped and admin-scoped session, permission, and security reports.",
    },
]


def _make_lifespan(cfg: Settings):
    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        """Validate startup configuration and cleanly release resources on shutdown."""
        cfg.validate_production_config()
        logger.info(
            "Starting %s v%s in %s mode",
            cfg.APP_NAME,
            cfg.APP_VERSION,
            cfg.ENVIRONMENT,
        )
        yield
        dispose_engine()
        logger.info("Shutdown complete for %s", cfg.APP_NAME)

    return lifespan


def _configure_openapi(app: FastAPI) -> None:
    """Attach security schemes and standardized error documentation to OpenAPI."""

    def custom_openapi() -> dict:
        if app.openapi_schema:
            return app.openapi_schema

        schema = get_openapi(
            title=app.title,
            version=app.version,
            description=app.description,
            routes=app.routes,
            tags=_OPENAPI_TAGS,
        )
        components = schema.setdefault("components", {})
        security_schemes = components.setdefault("securitySchemes", {})
        security_schemes["BearerAuth"] = {
            "type": "http",
            "scheme": "bearer",
            "bearerFormat": "JWT",
            "description": "Short-lived JWT access token issued by /api/v1/auth/login.",
        }
        app.openapi_schema = schema
        return app.openapi_schema

    app.openapi = custom_openapi  # type: ignore[method-assign]


def create_application(app_settings: Settings | None = None) -> FastAPI:
    """Create and configure the NEXTRACE FastAPI application instance."""
    cfg = app_settings or settings
    configure_logging(cfg.LOG_LEVEL)

    app = FastAPI(
        title=cfg.APP_NAME,
        version=cfg.APP_VERSION,
        description=(
            "NEXTRACE Consent-Based Security Testing & Monitoring Platform API. "
            "All camera and geolocation testing requires explicit browser user permission."
        ),
        openapi_url=f"{cfg.API_V1_PREFIX}/openapi.json",
        docs_url="/docs",
        redoc_url="/redoc",
        lifespan=_make_lifespan(cfg),
        responses={
            status.HTTP_400_BAD_REQUEST: {"model": ErrorResponse, "description": "Bad request"},
            status.HTTP_401_UNAUTHORIZED: {"model": ErrorResponse, "description": "Unauthorized"},
            status.HTTP_403_FORBIDDEN: {"model": ErrorResponse, "description": "Forbidden"},
            status.HTTP_404_NOT_FOUND: {"model": ErrorResponse, "description": "Not found"},
            status.HTTP_413_CONTENT_TOO_LARGE: {
                "model": ErrorResponse,
                "description": "Payload too large",
            },
            status.HTTP_422_UNPROCESSABLE_CONTENT: {
                "model": ErrorResponse,
                "description": "Validation error",
            },
            status.HTTP_429_TOO_MANY_REQUESTS: {
                "model": ErrorResponse,
                "description": "Rate limit exceeded",
            },
            status.HTTP_500_INTERNAL_SERVER_ERROR: {
                "model": ErrorResponse,
                "description": "Internal server error",
            },
        },
    )

    app.state.settings = cfg
    register_exception_handlers(app)

    app.add_middleware(
        RequestSizeLimitMiddleware,
        max_body_bytes=cfg.MAX_REQUEST_BODY_BYTES,
    )
    app.add_middleware(
        RateLimitMiddleware,
        limiter=rate_limiter,
        requests_per_minute=cfg.RATE_LIMIT_DEFAULT_PER_MINUTE,
        api_prefix=cfg.API_V1_PREFIX,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.cors_origins_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "X-Request-ID"],
    )
    app.add_middleware(
        SecurityHeadersMiddleware,
        is_production=cfg.is_production,
        api_prefix=cfg.API_V1_PREFIX,
    )
    app.add_middleware(RequestContextMiddleware)

    app.include_router(api_router, prefix=cfg.API_V1_PREFIX)
    app.include_router(diagnostic_router)

    @app.get("/", include_in_schema=False)
    def api_root() -> dict[str, str]:
        return {
            "service": cfg.APP_NAME,
            "version": cfg.APP_VERSION,
            "api_v1": cfg.API_V1_PREFIX,
            "docs": "/docs",
            "redoc": "/redoc",
        }

    _configure_openapi(app)
    return app


app = create_application()
