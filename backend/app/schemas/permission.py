import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

PermissionType = Literal["CAMERA", "GPS"]
PermissionEventType = Literal[
    "REQUESTED",
    "GRANTED",
    "DENIED",
    "DISMISSED",
    "UNAVAILABLE",
    "TIMEOUT",
    "REVOKED",
    "STOPPED",
    "CLEARED",
    "ERROR",
]

MetadataScalar = str | int | float | bool | None

_FORBIDDEN_METADATA_KEYS = frozenset(
    {
        # Camera raw media keys
        "image",
        "image_data",
        "frame",
        "snapshot",
        "photo",
        "video",
        "video_blob",
        "media_blob",
        "base64",
        "data_url",
        "stream_url",
        # Precise GPS coordinate keys
        "latitude",
        "longitude",
        "lat",
        "lng",
        "lon",
        "coords",
        "coordinates",
        "altitude",
        "accuracy",
        "heading",
        "speed",
        "exact_location",
        "street_address",
        "address",
    }
)

_ALLOWED_METADATA_KEYS = frozenset(
    {
        "browser_api",
        "permission_state",
        "device_count",
        "facing_mode",
        "track_stopped",
        "high_accuracy_requested",
        "timeout_ms",
        "error_name",
        "error_code",
        "reason",
        "coordinate_storage_policy",
        "media_storage_policy",
        "cleared",
    }
)


def _validate_minimized_metadata(
    value: dict[str, MetadataScalar] | None,
) -> dict[str, MetadataScalar] | None:
    """Enforce data minimization by blocking media blobs, GPS coordinates, and unknown keys."""
    if value is None:
        return None
    if len(value) > 15:
        raise ValueError("event_metadata cannot contain more than 15 keys.")

    cleaned: dict[str, MetadataScalar] = {}
    for raw_key, item in value.items():
        key = str(raw_key).strip()
        lowered = key.lower()
        if lowered in _FORBIDDEN_METADATA_KEYS:
            raise ValueError(
                f"Metadata key '{key}' is prohibited under NEXTRACE privacy minimization rules."
            )
        if lowered not in _ALLOWED_METADATA_KEYS:
            raise ValueError(
                f"Metadata key '{key}' is not in the permitted non-sensitive metadata allowlist."
            )
        if isinstance(item, str):
            trimmed = item.strip()
            if len(trimmed) > 200:
                raise ValueError(f"Metadata value for '{key}' exceeds 200 characters.")
            if trimmed.lower().startswith(("data:image/", "data:video/", "blob:")):
                raise ValueError(
                    f"Media URLs or data blobs are prohibited in metadata field '{key}'."
                )
            cleaned[lowered] = trimmed
        else:
            cleaned[lowered] = item
    return cleaned


class StrictPermissionSchema(BaseModel):
    """Base schema forbidding unknown fields (blocks client-supplied user_id or timestamps)."""

    model_config = ConfigDict(extra="forbid")


class PermissionEventCreateRequest(StrictPermissionSchema):
    """Payload to record an explicit user-initiated camera or GPS permission event."""

    permission_type: PermissionType
    event_type: PermissionEventType
    consent_given: bool = Field(..., description="Must be true after explicit user consent")
    user_initiated: bool = Field(
        default=True,
        description="Must be true; covert or automated background requests are rejected",
    )
    client_event_id: str | None = Field(default=None, min_length=8, max_length=64)
    event_metadata: dict[str, MetadataScalar] | None = Field(default=None)

    @field_validator("consent_given")
    @classmethod
    def require_explicit_consent(cls, value: bool) -> bool:
        if not value:
            raise ValueError("Explicit user consent is required to record a permission event.")
        return value

    @field_validator("user_initiated")
    @classmethod
    def require_user_initiation(cls, value: bool) -> bool:
        if not value:
            raise ValueError("Permission tests must be explicitly initiated by the user.")
        return value

    @field_validator("client_event_id")
    @classmethod
    def normalize_client_event_id(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned if cleaned else None

    @field_validator("event_metadata")
    @classmethod
    def validate_metadata(
        cls, value: dict[str, MetadataScalar] | None
    ) -> dict[str, MetadataScalar] | None:
        return _validate_minimized_metadata(value)


class ScopedPermissionEventRequest(StrictPermissionSchema):
    """Convenience schema for /camera/permission-event and /location/permission-event."""

    session_id: uuid.UUID
    event_type: PermissionEventType
    consent_given: bool
    user_initiated: bool = True
    client_event_id: str | None = Field(default=None, min_length=8, max_length=64)
    event_metadata: dict[str, MetadataScalar] | None = None

    @field_validator("consent_given")
    @classmethod
    def require_explicit_consent(cls, value: bool) -> bool:
        if not value:
            raise ValueError("Explicit user consent is required to record a permission event.")
        return value

    @field_validator("user_initiated")
    @classmethod
    def require_user_initiation(cls, value: bool) -> bool:
        if not value:
            raise ValueError("Permission tests must be explicitly initiated by the user.")
        return value

    @field_validator("event_metadata")
    @classmethod
    def validate_metadata(
        cls, value: dict[str, MetadataScalar] | None
    ) -> dict[str, MetadataScalar] | None:
        return _validate_minimized_metadata(value)


class PermissionStopOrClearRequest(StrictPermissionSchema):
    """Action request to stop camera test or clear GPS test metadata."""

    session_id: uuid.UUID
    client_event_id: str | None = Field(default=None, min_length=8, max_length=64)


class PermissionEventResponse(BaseModel):
    """Minimized permission event record returned to the authorized caller."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    session_id: uuid.UUID | None
    user_id: uuid.UUID
    permission_type: str
    event_type: str
    permission_status: str
    consent_given: bool
    user_initiated: bool
    client_event_id: str | None
    event_metadata: dict[str, Any] | None
    created_at: datetime
    expires_at: datetime | None
    cleared_at: datetime | None


class PermissionStatusSummaryResponse(BaseModel):
    """Latest non-sensitive permission test state for camera or GPS."""

    permission_type: str
    latest_event_type: str | None
    latest_status: str | None
    session_id: uuid.UUID | None
    recorded_at: datetime | None
    cleared_at: datetime | None


class LocationClearResponse(BaseModel):
    """Confirmation that minimized GPS test metadata was cleared."""

    cleared_events: int = Field(..., ge=0)
    message: str

