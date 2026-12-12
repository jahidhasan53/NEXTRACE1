from pydantic import BaseModel


class SystemHealthResponse(BaseModel):
    """System liveness status response."""

    status: str
    service: str
    version: str
    environment: str


class SystemReadinessResponse(BaseModel):
    """System readiness response including database connectivity state."""

    status: str
    database_configured: bool
    database_connected: bool


class SystemInfoResponse(BaseModel):
    """Public non-sensitive platform metadata and security policy notice."""

    app_name: str
    version: str
    environment: str
    api_prefix: str
    data_retention_days: int
    consent_policy: str

