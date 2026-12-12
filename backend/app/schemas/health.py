from pydantic import BaseModel


class HealthResponse(BaseModel):
    """Schema for the API v1 health check response."""

    status: str
    service: str
    version: str

