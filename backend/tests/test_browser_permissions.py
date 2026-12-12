"""Real Chromium permission flow using fake media and a synthetic GPS grant.

The browser is run headlessly in CI. Fake media prevents access to runner hardware;
the page is served from localhost (a browser secure context).
"""
from __future__ import annotations

import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest

playwright = pytest.importorskip("playwright.sync_api")
sync_playwright = playwright.sync_playwright

ROOT = Path(__file__).resolve().parents[1]


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


@pytest.mark.browser
def test_chromium_camera_and_gps_permission_flow(monkeypatch) -> None:
    port = _free_port()
    token = "ci-browser-test-token-unguessable-123456789"
    env = os.environ.copy()
    env.update({
        "NEXTRACE_DIAGNOSTIC_TOKEN": token,
        "NEXTRACE_DIAGNOSTIC_MODE": "combined",
        "NEXTRACE_DIAGNOSTIC_LABEL": "Chromium CI",
        "DATABASE_URL": "sqlite:///./ci_browser_test.db",
        "SECRET_KEY": "ci-browser-test-secret-key-not-for-production-123",
        "ENVIRONMENT": "testing",
    })
    process = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app.main:app",
         "--host", "127.0.0.1", "--port", str(port)],
        cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    base = f"http://127.0.0.1:{port}"
    try:
        import urllib.request
        for _ in range(80):
            if process.poll() is not None:
                raise AssertionError("NEXTRACE uvicorn exited before becoming ready")
            try:
                with urllib.request.urlopen(base + "/", timeout=0.5):
                    break
            except Exception:
                time.sleep(0.25)
        else:
            raise AssertionError("NEXTRACE server did not become ready")

        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(args=[
                "--use-fake-device-for-media-stream",
                "--use-fake-ui-for-media-stream",
                "--no-sandbox",
            ])
            context = browser.new_context(
                permissions=["camera", "geolocation"],
                geolocation={"latitude": 23.7806, "longitude": 90.4070},
            )
            page = context.new_page()
            page.goto(base + "/d/" + token, wait_until="domcontentloaded")
            page.locator("#start-check").click()
            page.wait_for_function(
                "() => document.querySelector('#camera-status').textContent.includes('local preview active')",
                timeout=15000,
            )
            page.wait_for_function(
                "() => document.querySelector('#gps-status').textContent.includes('Coordinates discarded')",
                timeout=15000,
            )
            assert page.locator("#camera-preview").is_visible()
            page.locator("#camera-stop").click()
            assert "stopped by the visitor" in page.locator("#camera-status").inner_text()

            page.wait_for_function(
                """async () => {
                    const response = await fetch(location.pathname + '/events');
                    const data = await response.json();
                    const names = new Set(data.events.map(event => event.event));
                    return ['CAMERA_GRANTED', 'GPS_GRANTED', 'CAMERA_STOPPED']
                        .every(name => names.has(name));
                }""",
                timeout=10000,
            )
            with urllib.request.urlopen(base + "/d/" + token + "/events") as response:
                payload = __import__("json").load(response)
            names = {event["event"] for event in payload["events"]}
            assert {"CAMERA_GRANTED", "GPS_GRANTED", "CAMERA_STOPPED"} <= names
            assert all(set(event) == {"id", "event", "timestamp"} for event in payload["events"])
            browser.close()
    finally:
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
