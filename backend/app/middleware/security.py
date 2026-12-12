import re
import uuid

from fastapi import Request, Response
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint

from app.schemas.common import ErrorResponse

_REQUEST_ID_PATTERN = re.compile(r"^[A-Za-z0-9._-]{1,64}$")


class RequestContextMiddleware(BaseHTTPMiddleware):
    """Attach a validated correlation ID to each request and response."""

    async def dispatch(
        self, request: Request, call_next: RequestResponseEndpoint
    ) -> Response:
        incoming_id = request.headers.get("X-Request-ID", "").strip()
        request_id = (
            incoming_id
            if incoming_id and _REQUEST_ID_PATTERN.match(incoming_id)
            else str(uuid.uuid4())
        )
        request.state.request_id = request_id
        response = await call_next(request)
        response.headers["X-Request-ID"] = request_id
        return response


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """Apply defense-in-depth HTTP security headers to all responses."""

    def __init__(self, app, *, is_production: bool = False, api_prefix: str = "/api/v1") -> None:
        super().__init__(app)
        self.is_production = is_production
        self.api_prefix = api_prefix

    async def dispatch(
        self, request: Request, call_next: RequestResponseEndpoint
    ) -> Response:
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault("X-Permitted-Cross-Domain-Policies", "none")
        # Camera and geolocation remain restricted to explicit same-origin user consent prompts.
        response.headers.setdefault(
            "Permissions-Policy", "camera=(self), geolocation=(self), microphone=()"
        )
        if request.url.path.startswith(self.api_prefix):
            response.headers.setdefault("Cache-Control", "no-store")
            response.headers.setdefault("Pragma", "no-cache")
        if self.is_production:
            response.headers.setdefault(
                "Strict-Transport-Security", "max-age=31536000; includeSubDomains"
            )
        return response


class RequestSizeLimitMiddleware(BaseHTTPMiddleware):
    """Reject requests whose body exceeds the configured maximum size."""

    def __init__(self, app, *, max_body_bytes: int) -> None:
        super().__init__(app)
        self.max_body_bytes = max_body_bytes

    async def dispatch(
        self, request: Request, call_next: RequestResponseEndpoint
    ) -> Response:
        content_length = request.headers.get("content-length")
        if content_length is not None:
            try:
                if int(content_length) > self.max_body_bytes:
                    return self._payload_too_large(request)
            except ValueError:
                return self._bad_content_length(request)

        body = await request.body()
        if len(body) > self.max_body_bytes:
            return self._payload_too_large(request)

        return await call_next(request)

    def _payload_too_large(self, request: Request) -> JSONResponse:
        request_id = getattr(request.state, "request_id", None)
        payload = ErrorResponse(
            detail=f"Request body exceeds maximum allowed size of {self.max_body_bytes} bytes.",
            error_code="PAYLOAD_TOO_LARGE",
            request_id=request_id,
        )
        return JSONResponse(status_code=413, content=payload.model_dump(mode="json"))

    @staticmethod
    def _bad_content_length(request: Request) -> JSONResponse:
        request_id = getattr(request.state, "request_id", None)
        payload = ErrorResponse(
            detail="Invalid Content-Length header.",
            error_code="INVALID_HEADER",
            request_id=request_id,
        )
        return JSONResponse(status_code=400, content=payload.model_dump(mode="json"))

