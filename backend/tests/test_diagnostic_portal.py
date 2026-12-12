from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_application
from app.web.diagnostic import _EVENTS


def test_diagnostic_page_and_coarse_events(monkeypatch) -> None:
    """A valid run token serves the page and records status without accepting payload extras."""
    token = "test-only-diagnostic-token-that-is-long-enough"
    monkeypatch.setenv("NEXTRACE_DIAGNOSTIC_TOKEN", token)
    monkeypatch.setenv("NEXTRACE_DIAGNOSTIC_MODE", "camera")
    monkeypatch.setenv("NEXTRACE_DIAGNOSTIC_LABEL", "pytest session")
    _EVENTS.clear()

    cfg = Settings(
        ENVIRONMENT="testing",
        SECRET_KEY="diagnostic_portal_test_secret_key_at_least_32_chars",
    )
    with TestClient(create_application(cfg)) as client:
        page = client.get(f"/d/{token}")
        assert page.status_code == 200
        assert "pytest session" in page.text
        assert 'data-mode="camera"' in page.text
        assert "GPS coordinates are used only" in page.text

        assert client.get("/d/not-the-token").status_code == 404
        accepted = client.post(f"/d/{token}/event", json={"event": "CAMERA_GRANTED"})
        assert accepted.status_code == 200
        events = client.get(f"/d/{token}/events").json()["events"]
        assert events[-1]["event"] == "CAMERA_GRANTED"

        rejected = client.post(
            f"/d/{token}/event",
            json={"event": "GPS_GRANTED", "latitude": 23.7},
        )
        assert rejected.status_code == 422
