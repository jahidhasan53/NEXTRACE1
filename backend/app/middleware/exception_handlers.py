from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.logging import get_logger
from app.schemas.common import ErrorResponse

logger = get_logger(__name__)


def _request_id(request: Request) -> str | None:
    return getattr(request.state, "request_id", None)


def register_exception_handlers(app: FastAPI) -> None:
    """Register safe exception handlers that never expose internal stack traces."""

    @app.exception_handler(StarletteHTTPException)
    async def http_exception_handler(
        request: Request, exc: StarletteHTTPException
    ) -> JSONResponse:
        detail = exc.detail if isinstance(exc.detail, str) else "Request error."
        payload = ErrorResponse(
            detail=detail,
            error_code=f"HTTP_{exc.status_code}",
            request_id=_request_id(request),
        )
        return JSONResponse(
            status_code=exc.status_code,
            content=payload.model_dump(mode="json"),
            headers=exc.headers,
        )

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        first_error = exc.errors()[0] if exc.errors() else None
        if first_error:
            loc = ".".join(str(part) for part in first_error.get("loc", ()) if part != "body")
            msg = first_error.get("msg", "Invalid input.")
            detail = f"Validation error on '{loc}': {msg}" if loc else f"Validation error: {msg}"
        else:
            detail = "Invalid request payload."

        payload = ErrorResponse(
            detail=detail,
            error_code="VALIDATION_ERROR",
            request_id=_request_id(request),
        )
        return JSONResponse(status_code=422, content=payload.model_dump(mode="json"))

    @app.exception_handler(SQLAlchemyError)
    async def database_exception_handler(
        request: Request, exc: SQLAlchemyError
    ) -> JSONResponse:
        logger.error("Database error occurred [request_id=%s]: %s", _request_id(request), type(exc).__name__)
        payload = ErrorResponse(
            detail="A database operation failed.",
            error_code="DATABASE_ERROR",
            request_id=_request_id(request),
        )
        return JSONResponse(status_code=500, content=payload.model_dump(mode="json"))

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
        logger.exception("Unhandled error occurred [request_id=%s]", _request_id(request))
        payload = ErrorResponse(
            detail="An unexpected internal error occurred.",
            error_code="INTERNAL_SERVER_ERROR",
            request_id=_request_id(request),
        )
        return JSONResponse(status_code=500, content=payload.model_dump(mode="json"))

