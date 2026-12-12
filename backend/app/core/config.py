from functools import lru_cache
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_INSECURE_SECRET_PLACEHOLDERS = {
    "",
    "changeme",
    "change_me",
    "secret",
    "replace_with_a_cryptographically_secure_random_secret",
    "replace_with_a_cryptographically_secure_random_secret_min_32_chars",
}


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    APP_NAME: str = "NEXTRACE"
    APP_VERSION: str = "1.0.0"
    ENVIRONMENT: Literal["development", "testing", "staging", "production"] = "development"
    DEBUG: bool = False
    API_V1_PREFIX: str = "/api/v1"
    LOG_LEVEL: str = "INFO"

    HOST: str = "127.0.0.1"
    PORT: int = Field(default=8000, ge=1, le=65535)
    CORS_ORIGINS: str = "http://localhost:5173"

    DATABASE_URL: str = ""
    DB_POOL_SIZE: int = Field(default=10, ge=1, le=100)
    DB_MAX_OVERFLOW: int = Field(default=20, ge=0, le=100)
    DB_POOL_TIMEOUT: int = Field(default=30, ge=1, le=300)
    DB_POOL_RECYCLE: int = Field(default=1800, ge=60, le=86400)
    DB_ECHO: bool = False

    SECRET_KEY: str = ""
    JWT_ALGORITHM: Literal["HS256", "HS384", "HS512"] = "HS256"
    JWT_ISSUER: str = "nextrace-api"
    JWT_AUDIENCE: str = "nextrace-client"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = Field(default=15, ge=1, le=60)
    REFRESH_TOKEN_EXPIRE_DAYS: int = Field(default=7, ge=1, le=90)
    PASSWORD_RESET_TOKEN_EXPIRE_MINUTES: int = Field(default=15, ge=5, le=60)

    REFRESH_COOKIE_NAME: str = "nextrace_refresh_token"
    CSRF_COOKIE_NAME: str = "nextrace_csrf_token"
    CSRF_HEADER_NAME: str = "X-CSRF-Token"
    COOKIE_SAMESITE: Literal["lax", "strict", "none"] = "lax"
    COOKIE_SECURE: bool | None = None
    COOKIE_PATH: str = "/api/v1/auth"

    ACCOUNT_LOCKOUT_THRESHOLD: int = Field(default=5, ge=3, le=20)
    ACCOUNT_LOCKOUT_MINUTES: int = Field(default=15, ge=1, le=1440)

    MAX_REQUEST_BODY_BYTES: int = Field(default=1_048_576, ge=1024, le=52_428_800)
    RATE_LIMIT_DEFAULT_PER_MINUTE: int = Field(default=120, ge=1, le=10_000)
    RATE_LIMIT_LOGIN_PER_MINUTE: int = Field(default=5, ge=1, le=1000)

    DATA_RETENTION_DAYS: int = Field(default=90, ge=1, le=3650)

    MAX_ACTIVE_SESSIONS_PER_USER: int = Field(default=3, ge=1, le=50)
    DEFAULT_SESSION_DURATION_MINUTES: int = Field(default=60, ge=5, le=1440)
    MAX_SESSION_DURATION_MINUTES: int = Field(default=240, ge=5, le=10080)

    SERVE_FRONTEND_DIST: bool = True
    FRONTEND_DIST_DIR: str = ""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore",
    )

    @field_validator("LOG_LEVEL")
    @classmethod
    def validate_log_level(cls, value: str) -> str:
        """Normalize and validate the configured log level."""
        normalized = value.strip().upper()
        allowed = {"CRITICAL", "ERROR", "WARNING", "INFO", "DEBUG"}
        if normalized not in allowed:
            raise ValueError(f"LOG_LEVEL must be one of {sorted(allowed)}")
        return normalized

    @property
    def cors_origins_list(self) -> list[str]:
        """Parse comma-separated CORS origins into a strict allowlist."""
        return [origin.strip() for origin in self.CORS_ORIGINS.split(",") if origin.strip()]

    @property
    def is_production(self) -> bool:
        """Return True when running in production environment."""
        return self.ENVIRONMENT == "production"

    @property
    def effective_cookie_secure(self) -> bool:
        """Use Secure cookies by default in production and allow local HTTP in dev/test."""
        if self.COOKIE_SECURE is not None:
            return self.COOKIE_SECURE
        return self.is_production

    def validate_production_config(self) -> None:
        """Validate strict security and database requirements for production."""
        if not self.is_production:
            return

        errors: list[str] = []

        if self.DEBUG:
            errors.append("DEBUG must be false in production.")

        secret_normalized = self.SECRET_KEY.strip()
        if (
            secret_normalized.lower() in _INSECURE_SECRET_PLACEHOLDERS
            or len(secret_normalized) < 32
        ):
            errors.append(
                "SECRET_KEY must be set to a strong random value (>= 32 characters) in production."
            )

        if not self.DATABASE_URL or not self.DATABASE_URL.startswith("postgresql"):
            errors.append("DATABASE_URL must be configured with a PostgreSQL URL in production.")

        origins = self.cors_origins_list
        if not origins or "*" in origins:
            errors.append(
                "CORS_ORIGINS must specify an explicit origin allowlist without '*' in production."
            )

        if not self.effective_cookie_secure:
            errors.append("COOKIE_SECURE must be true in production (HTTPS required).")

        if self.COOKIE_SAMESITE == "none" and not self.effective_cookie_secure:
            errors.append("COOKIE_SAMESITE='none' requires COOKIE_SECURE=true.")

        if not self.JWT_ISSUER.strip() or not self.JWT_AUDIENCE.strip():
            errors.append("JWT_ISSUER and JWT_AUDIENCE must be non-empty in production.")

        if errors:
            raise ValueError("Invalid production configuration: " + " ".join(errors))


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings instance."""
    return Settings()


settings = get_settings()
