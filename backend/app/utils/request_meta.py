from fastapi import Request

from app.middleware.rate_limit import extract_client_ip


def extract_request_metadata(request: Request) -> tuple[str | None, str | None, str | None]:
    """Extract client IP, User-Agent, and correlation X-Request-ID from a request."""
    return (
        extract_client_ip(request),
        request.headers.get("User-Agent"),
        getattr(request.state, "request_id", None),
    )

