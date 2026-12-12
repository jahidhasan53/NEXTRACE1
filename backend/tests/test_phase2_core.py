import logging

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.core.logging import SensitiveDataFilter
from app.db.session import build_engine, check_database_health
from app.main import create_application


def test_health_and_system_endpoints(client: TestClient) -> None:
    """Verify /api/v1/health, /api/v1/system/health, and /api/v1/system/info."""
    health_res = client.get("/api/v1/health")
    assert health_res.status_code == 200
    assert health_res.json()["status"] == "ok"

    sys_health = client.get("/api/v1/system/health")
    assert sys_health.status_code == 200
    assert sys_health.json()["version"] == "1.0.0"

    info_res = client.get("/api/v1/system/info")
    assert info_res.status_code == 200
    info_body = info_res.json()
    assert info_body["app_name"] == "NEXTRACE"
    assert "SECRET_KEY" not in str(info_body)
    assert "DATABASE_URL" not in str(info_body)
    assert "Explicit user consent" in info_body["consent_policy"]


def test_security_headers_and_request_id(client: TestClient) -> None:
    """Verify defense-in-depth security headers and X-Request-ID propagation."""
    res = client.get("/api/v1/system/health", headers={"X-Request-ID": "trace-123"})
    assert res.status_code == 200
    assert res.headers["X-Request-ID"] == "trace-123"
    assert res.headers["X-Content-Type-Options"] == "nosniff"
    assert res.headers["X-Frame-Options"] == "DENY"
    assert res.headers["Referrer-Policy"] == "strict-origin-when-cross-origin"
    assert res.headers["Cache-Control"] == "no-store"
    assert "camera=(self)" in res.headers["Permissions-Policy"]
    assert "geolocation=(self)" in res.headers["Permissions-Policy"]


def test_openapi_docs_routes_available(client: TestClient) -> None:
    """Verify Swagger UI (/docs), ReDoc (/redoc), and versioned OpenAPI schema."""
    assert client.get("/docs").status_code == 200
    assert client.get("/redoc").status_code == 200

    openapi_res = client.get("/api/v1/openapi.json")
    assert openapi_res.status_code == 200
    schema = openapi_res.json()
    assert schema["info"]["title"] == "NEXTRACE"
    assert "BearerAuth" in schema["components"]["securitySchemes"]


def test_production_config_validation_rejects_insecure_defaults() -> None:
    """Production startup must fail if DEBUG=True, weak SECRET_KEY, or wildcard CORS is used."""
    insecure = Settings(
        ENVIRONMENT="production",
        DEBUG=True,
        SECRET_KEY="changeme",
        DATABASE_URL="",
        CORS_ORIGINS="*",
    )
    with pytest.raises(ValueError, match="Invalid production configuration"):
        insecure.validate_production_config()

    valid = Settings(
        ENVIRONMENT="production",
        DEBUG=False,
        SECRET_KEY="A_Very_Strong_Random_Secret_Key_At_Least_32_Chars_Long",
        DATABASE_URL="postgresql+psycopg://user:pass@localhost:5432/nextrace_db",
        CORS_ORIGINS="https://nextrace.example.com",
    )
    valid.validate_production_config()


def test_request_size_limit_enforcement() -> None:
    """Requests exceeding MAX_REQUEST_BODY_BYTES must be rejected with 413."""
    small_limit_settings = Settings(
        ENVIRONMENT="testing",
        MAX_REQUEST_BODY_BYTES=1024,
    )
    app = create_application(small_limit_settings)
    with TestClient(app) as local_client:
        oversized_payload = {"data": "x" * 2000}
        res = local_client.post("/api/v1/system/health", json=oversized_payload)
        assert res.status_code == 413
        assert res.json()["error_code"] == "PAYLOAD_TOO_LARGE"


def test_rate_limit_enforcement() -> None:
    """API requests exceeding configured rate limit must return 429 with Retry-After."""
    strict_settings = Settings(
        ENVIRONMENT="testing",
        RATE_LIMIT_DEFAULT_PER_MINUTE=3,
    )
    app = create_application(strict_settings)
    with TestClient(app) as local_client:
        for _ in range(3):
            assert local_client.get("/api/v1/system/health").status_code == 200

        blocked = local_client.get("/api/v1/system/health")
        assert blocked.status_code == 429
        assert blocked.json()["error_code"] == "RATE_LIMIT_EXCEEDED"
        assert int(blocked.headers["Retry-After"]) >= 1


def test_safe_unhandled_exception_hides_internal_details() -> None:
    """Unhandled exceptions must return standardized 500 JSON without stack traces."""
    app = create_application(Settings(ENVIRONMENT="testing"))

    @app.get("/api/v1/test-crash")
    def crash_route() -> None:
        raise RuntimeError("sensitive internal connection detail")

    with TestClient(app, raise_server_exceptions=False) as local_client:
        res = local_client.get("/api/v1/test-crash")
        assert res.status_code == 500
        body = res.json()
        assert body["error_code"] == "INTERNAL_SERVER_ERROR"
        assert "sensitive internal connection detail" not in body["detail"]


def test_sensitive_data_log_filter_redacts_secrets() -> None:
    """Logging filter must mask passwords, tokens, and secrets."""
    log_filter = SensitiveDataFilter()
    record = logging.LogRecord(
        name="test",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg="Attempting auth with password=my_secret_pass and token=abc123xyz",
        args=(),
        exc_info=None,
    )
    assert log_filter.filter(record) is True
    assert "my_secret_pass" not in record.msg
    assert "abc123xyz" not in record.msg
    assert "[REDACTED]" in record.msg


def test_database_engine_health_probe_with_sqlite() -> None:
    """Database session builder and health check work cleanly with a valid engine."""
    sqlite_engine = build_engine("sqlite:///:memory:")
    assert sqlite_engine is not None
    assert check_database_health(sqlite_engine) is True
    sqlite_engine.dispose()

