from datetime import datetime, timezone
from typing import Generic, TypeVar

from pydantic import BaseModel, Field

T = TypeVar("T")


class ErrorResponse(BaseModel):
    """Standardized API error payload avoiding internal detail exposure."""

    detail: str = Field(..., description="Human-readable safe error description")
    error_code: str = Field(..., description="Machine-readable error identifier")
    request_id: str | None = Field(
        default=None, description="Correlation identifier for request tracing"
    )
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class MessageResponse(BaseModel):
    """Generic success message response."""

    message: str


class PaginatedResponse(BaseModel, Generic[T]):
    """Standard paginated collection envelope."""

    items: list[T]
    total: int = Field(..., ge=0)
    page: int = Field(..., ge=1)
    page_size: int = Field(..., ge=1)
    total_pages: int = Field(..., ge=0)

