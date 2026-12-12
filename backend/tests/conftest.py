from collections.abc import Generator

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_application
from app.middleware.rate_limit import rate_limiter


@pytest.fixture(autouse=True)
def _reset_rate_limiter() -> Generator[None, None, None]:
    """Ensure rate-limiter buckets start clean for every test."""
    rate_limiter.reset()
    yield
    rate_limiter.reset()


@pytest.fixture
def test_settings() -> Settings:
    """Provide safe isolated testing settings."""
    return Settings(
        ENVIRONMENT="testing",
        DEBUG=False,
        DATABASE_URL="sqlite:///:memory:",
        SECRET_KEY="test_secret_key_for_automated_testing_only_12345",
        CORS_ORIGINS="http://localhost:5173",
        RATE_LIMIT_DEFAULT_PER_MINUTE=120,
        MAX_REQUEST_BODY_BYTES=1_048_576,
    )


@pytest.fixture
def client(test_settings: Settings) -> Generator[TestClient, None, None]:
    """Provide a FastAPI TestClient using isolated test settings."""
    app = create_application(test_settings)
    with TestClient(app) as test_client:
        yield test_client
