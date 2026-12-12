import importlib.util
from pathlib import Path

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_application

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def _load_launcher_module():
    spec = importlib.util.spec_from_file_location(
        "nextrace_launcher", PROJECT_ROOT / "nextrace.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_single_port_spa_serving_and_api_404_isolation(tmp_path: Path) -> None:
    """FastAPI serves built SPA routes when dist exists while keeping API 404s as JSON."""
    dist_dir = tmp_path / "dist"
    assets_dir = dist_dir / "assets"
    assets_dir.mkdir(parents=True)
    (dist_dir / "index.html").write_text("<html><body>NEXTRACE SPA</body></html>", encoding="utf-8")
    (assets_dir / "app.js").write_text("console.log('ok');", encoding="utf-8")

    cfg = Settings(
        ENVIRONMENT="testing",
        SECRET_KEY="phase10_spa_test_secret_key_at_least_32_chars",
        SERVE_FRONTEND_DIST=True,
        FRONTEND_DIST_DIR=str(dist_dir),
    )
    app = create_application(cfg)

    with TestClient(app) as client:
        root_res = client.get("/")
        assert root_res.status_code == 200
        assert "NEXTRACE SPA" in root_res.text

        spa_route = client.get("/consent")
        assert spa_route.status_code == 200
        assert "NEXTRACE SPA" in spa_route.text

        asset_res = client.get("/assets/app.js")
        assert asset_res.status_code == 200

        # Unknown /api/v1 path must still return structured JSON 404 (not index.html)
        api_404 = client.get("/api/v1/does-not-exist")
        assert api_404.status_code == 404
        assert api_404.json()["error_code"] == "HTTP_404"


def test_kali_launcher_url_extractors_and_runtime_env() -> None:
    """Verify Cloudflare/Ngrok URL parsing and dynamic non-hardcoded SECRET_KEY generation."""
    launcher = _load_launcher_module()

    cf_sample = "2026-12-12T04:00:00Z INF +  https://nextrace-demo-test.trycloudflare.com  +"
    assert (
        launcher.extract_cloudflare_url(cf_sample)
        == "https://nextrace-demo-test.trycloudflare.com"
    )
    assert launcher.extract_cloudflare_url("no tunnel url here") is None

    ngrok_sample = "lvl=info msg=\"started tunnel\" url=https://a1b2-99-88.ngrok-free.app"
    assert (
        launcher.extract_ngrok_url(ngrok_sample)
        == "https://a1b2-99-88.ngrok-free.app"
    )

    env1 = launcher.build_runtime_env(8000)
    env2 = launcher.build_runtime_env(8000)
    assert len(env1["SECRET_KEY"]) >= 32
    assert env1["SECRET_KEY"] != env2["SECRET_KEY"]
    assert env1["SERVE_FRONTEND_DIST"] == "true"

