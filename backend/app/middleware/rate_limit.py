import math
import threading
import time
from collections import deque

from fastapi import Request, Response
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint

from app.schemas.common import ErrorResponse


class InMemoryRateLimiter:
    """Thread-safe sliding-window rate limiter with bounded bucket cleanup."""

    def __init__(self, max_buckets: int = 10_000) -> None:
        self._buckets: dict[str, deque[float]] = {}
        self._lock = threading.Lock()
        self._max_buckets = max_buckets

    def check(self, key: str, limit: int, window_seconds: int = 60) -> tuple[bool, int]:
        """Check and record an attempt; returns (allowed, retry_after_seconds)."""
        now = time.monotonic()
        cutoff = now - window_seconds

        with self._lock:
            if len(self._buckets) > self._max_buckets:
                self._prune_stale(cutoff)

            timestamps = self._buckets.setdefault(key, deque())
            while timestamps and timestamps[0] <= cutoff:
                timestamps.popleft()

            if len(timestamps) >= limit:
                retry_after = max(1, math.ceil(window_seconds - (now - timestamps[0])))
                return False, retry_after

            timestamps.append(now)
            return True, 0

    def reset(self) -> None:
        """Clear all rate-limit buckets (primarily for test isolation)."""
        with self._lock:
            self._buckets.clear()

    def _prune_stale(self, cutoff: float) -> None:
        stale_keys = [
            bucket_key
            for bucket_key, timestamps in self._buckets.items()
            if not timestamps or timestamps[-1] <= cutoff
        ]
        for bucket_key in stale_keys:
            del self._buckets[bucket_key]


rate_limiter = InMemoryRateLimiter()


def extract_client_ip(request: Request) -> str:
    """Extract client IP address for rate-limiting keys."""
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


class RateLimitMiddleware(BaseHTTPMiddleware):
    """Apply default per-IP API rate limiting across versioned endpoints."""

    def __init__(
        self,
        app,
        *,
        limiter: InMemoryRateLimiter,
        requests_per_minute: int,
        api_prefix: str = "/api/v1",
    ) -> None:
        super().__init__(app)
        self.limiter = limiter
        self.requests_per_minute = requests_per_minute
        self.api_prefix = api_prefix

    async def dispatch(
        self, request: Request, call_next: RequestResponseEndpoint
    ) -> Response:
        path = request.url.path
        if not path.startswith(self.api_prefix) or path.endswith("/openapi.json"):
            return await call_next(request)

        client_ip = extract_client_ip(request)
        allowed, retry_after = self.limiter.check(
            key=f"api:{client_ip}",
            limit=self.requests_per_minute,
            window_seconds=60,
        )
        if not allowed:
            request_id = getattr(request.state, "request_id", None)
            payload = ErrorResponse(
                detail="Too many requests. Please try again later.",
                error_code="RATE_LIMIT_EXCEEDED",
                request_id=request_id,
            )
            return JSONResponse(
                status_code=429,
                content=payload.model_dump(mode="json"),
                headers={"Retry-After": str(retry_after)},
            )

        return await call_next(request)

