#!/usr/bin/env python3
"""
NEXTRACE Launcher — Kali Linux & Cross-Platform Tunnel Runner.

Starts the NEXTRACE platform (FastAPI backend + built React frontend) on a single
local port and optionally exposes it via an auto-generated HTTPS tunnel:
  [1] Cloudflare Tunnel (cloudflared)
  [2] Ngrok Tunnel (ngrok)
  [3] Local Only

All camera and geolocation diagnostics strictly enforce explicit user consent.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent
BACKEND_DIR = ROOT_DIR / "backend"
FRONTEND_DIR = ROOT_DIR / "frontend"

_CLOUDFLARE_URL_RE = re.compile(r"https://[a-zA-Z0-9-]+\.trycloudflare\.com")
_NGROK_URL_RE = re.compile(r"https://[a-zA-Z0-9.-]+\.ngrok(?:-free)?\.(?:app|io|dev)")


def extract_cloudflare_url(text: str) -> str | None:
    """Extract an auto-generated trycloudflare.com HTTPS URL from cloudflared output."""
    match = _CLOUDFLARE_URL_RE.search(text)
    return match.group(0) if match else None


def extract_ngrok_url(text: str) -> str | None:
    """Extract an Ngrok HTTPS URL from stdout or Ngrok API JSON text."""
    match = _NGROK_URL_RE.search(text)
    return match.group(0) if match else None


def resolve_backend_python() -> str:
    """Prefer backend virtualenv Python when present; otherwise use current interpreter."""
    candidates = [
        BACKEND_DIR / ".venv" / "bin" / "python",
        BACKEND_DIR / ".venv" / "Scripts" / "python.exe",
        BACKEND_DIR / "venv" / "bin" / "python",
        BACKEND_DIR / "venv" / "Scripts" / "python.exe",
    ]
    for candidate in candidates:
        if candidate.is_file():
            return str(candidate)
    return sys.executable


def ensure_frontend_built() -> None:
    """Build frontend/dist automatically if missing and npm is available."""
    dist_index = FRONTEND_DIR / "dist" / "index.html"
    if dist_index.is_file():
        return

    npm_bin = shutil.which("npm")
    if not npm_bin:
        print(
            "[!] frontend/dist not found and npm is not installed. "
            "API docs (/docs) will still be served; run 'bash install.sh' to build the web UI."
        )
        return

    print("[*] Building frontend production bundle (frontend/dist)...")
    if not (FRONTEND_DIR / "node_modules").is_dir():
        subprocess.run([npm_bin, "install"], cwd=str(FRONTEND_DIR), check=True)
    subprocess.run([npm_bin, "run", "build"], cwd=str(FRONTEND_DIR), check=True)


def build_runtime_env(port: int) -> dict[str, str]:
    """Build runtime environment variables without hardcoded secrets."""
    env = os.environ.copy()
    env.setdefault("DATABASE_URL", "sqlite:///./nextrace_local_dev.db")
    env.setdefault("ENVIRONMENT", "development")
    env.setdefault("DEBUG", "false")
    env.setdefault("SERVE_FRONTEND_DIST", "true")
    env.setdefault(
        "CORS_ORIGINS",
        f"http://127.0.0.1:{port},http://localhost:{port}",
    )
    if not env.get("SECRET_KEY"):
        env["SECRET_KEY"] = secrets.token_urlsafe(48)
    return env


def initialize_database(python_exe: str, env: dict[str, str]) -> None:
    """Run Alembic migrations and idempotent role/settings seeding."""
    print("[*] Applying database migrations...")
    subprocess.run(
        [python_exe, "-m", "alembic", "upgrade", "head"],
        cwd=str(BACKEND_DIR),
        env=env,
        check=True,
    )
    subprocess.run(
        [
            python_exe,
            "-c",
            (
                "from app.db.session import SessionLocal; "
                "from app.db.init_db import init_db; "
                "db = SessionLocal(); init_db(db); db.close()"
            ),
        ],
        cwd=str(BACKEND_DIR),
        env=env,
        check=True,
    )


def wait_for_local_server(host: str, port: int, timeout_seconds: int = 20) -> bool:
    """Poll local health endpoint until Uvicorn is ready."""
    health_url = f"http://{host}:{port}/api/v1/system/health"
    deadline = time.monotonic() + timeout_seconds
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(health_url, timeout=2.0) as resp:
                if resp.status == 200:
                    return True
        except (urllib.error.URLError, TimeoutError, OSError):
            time.sleep(0.3)
    return False


def start_cloudflare_tunnel(host: str, port: int) -> tuple[subprocess.Popen[str], str]:
    """Start a Cloudflare Quick Tunnel and return (process, generated_https_url)."""
    cf_bin = shutil.which("cloudflared")
    if not cf_bin:
        raise RuntimeError(
            "cloudflared is not installed.\n"
            "Install on Kali Linux:\n"
            "  curl -fsSL https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-amd64.deb -o /tmp/cloudflared.deb && sudo dpkg -i /tmp/cloudflared.deb"
        )

    print("[*] Starting Cloudflare Quick Tunnel...")
    proc = subprocess.Popen(
        [cf_bin, "tunnel", "--url", f"http://{host}:{port}", "--no-autoupdate"],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        bufsize=1,
    )

    deadline = time.monotonic() + 30
    assert proc.stdout is not None
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            raise RuntimeError("cloudflared exited unexpectedly before generating a URL.")
        line = proc.stdout.readline()
        if not line:
            time.sleep(0.1)
            continue
        url = extract_cloudflare_url(line)
        if url:
            return proc, url

    proc.terminate()
    raise RuntimeError("Timed out waiting for Cloudflare Quick Tunnel URL.")


def _query_ngrok_api_url() -> str | None:
    try:
        with urllib.request.urlopen(
            "http://127.0.0.1:4040/api/tunnels", timeout=1.5
        ) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            for tunnel in data.get("tunnels", []):
                public_url = str(tunnel.get("public_url", ""))
                if public_url.startswith("https://"):
                    return public_url
    except (urllib.error.URLError, json.JSONDecodeError, TimeoutError, OSError):
        return None
    return None


def start_ngrok_tunnel(port: int) -> tuple[subprocess.Popen[str], str]:
    """Start an Ngrok HTTP tunnel and return (process, generated_https_url)."""
    ngrok_bin = shutil.which("ngrok")
    if not ngrok_bin:
        raise RuntimeError(
            "ngrok is not installed.\n"
            "Install on Kali Linux:\n"
            "  curl -sSL https://ngrok-agent.s3.amazonaws.com/ngrok.asc | sudo tee /etc/apt/trusted.gpg.d/ngrok.asc >/dev/null\n"
            "  echo 'deb https://ngrok-agent.s3.amazonaws.com buster main' | sudo tee /etc/apt/sources.list.d/ngrok.list\n"
            "  sudo apt update && sudo apt install -y ngrok\n"
            "  ngrok config add-authtoken <YOUR_NGROK_TOKEN>"
        )

    print("[*] Starting Ngrok Tunnel...")
    proc = subprocess.Popen(
        [ngrok_bin, "http", str(port), "--log=stdout"],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        bufsize=1,
    )

    deadline = time.monotonic() + 25
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            out = proc.stdout.read() if proc.stdout else ""
            raise RuntimeError(
                f"ngrok exited unexpectedly. Ensure your authtoken is configured ('ngrok config add-authtoken <TOKEN>').\n{out}"
            )
        api_url = _query_ngrok_api_url()
        if api_url:
            return proc, api_url
        time.sleep(0.4)

    proc.terminate()
    raise RuntimeError("Timed out waiting for Ngrok tunnel URL.")


def select_provider_interactively() -> str:
    """Display interactive tunnel selection menu."""
    print(
        "\n============================================================\n"
        "  NEXTRACE — Consent-Based Security Testing Platform\n"
        "  Kali Linux / Cross-Platform Tunnel Launcher\n"
        "============================================================\n"
        "[!] Ethical Notice: Explicit user consent is mandatory for all\n"
        "    camera and geolocation tests. Covert collection is blocked.\n\n"
        "Select Tunnel Provider:\n"
        "  [1] Cloudflare Tunnel (Auto-generated trycloudflare.com link)\n"
        "  [2] Ngrok Tunnel      (Auto-generated ngrok HTTPS link)\n"
        "  [3] Local Only        (No public tunnel)\n"
    )
    while True:
        choice = input("Enter option [1/2/3]: ").strip()
        if choice == "1":
            return "cloudflare"
        if choice == "2":
            return "ngrok"
        if choice == "3":
            return "local"
        print("Invalid selection. Please enter 1, 2, or 3.")


def print_live_links(base_url: str) -> None:
    """Print generated web and API URLs clearly to the terminal."""
    clean = base_url.rstrip("/")
    print(
        "\n------------------------------------------------------------\n"
        "[+] NEXTRACE IS LIVE!\n"
        f"[+] Public Web Page (Consent Test) : {clean}/\n"
        f"[+] Operator Dashboard / Login     : {clean}/login\n"
        f"[+] API Swagger Documentation      : {clean}/docs\n"
        "------------------------------------------------------------\n"
        "Press Ctrl+C to stop server and tunnel.\n"
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="NEXTRACE Kali Linux & Tunnel Launcher")
    parser.add_argument(
        "--provider",
        choices=["cloudflare", "ngrok", "local"],
        default=None,
        help="Tunnel provider (omit for interactive [1] Cloudflare / [2] Ngrok menu)",
    )
    parser.add_argument("--host", default="127.0.0.1", help="Local bind host")
    parser.add_argument("--port", type=int, default=8000, help="Local bind port")
    args = parser.parse_args()

    provider = args.provider or select_provider_interactively()
    python_exe = resolve_backend_python()
    ensure_frontend_built()
    env = build_runtime_env(args.port)
    initialize_database(python_exe, env)

    print(f"[*] Starting NEXTRACE server on http://{args.host}:{args.port} ...")
    server_proc = subprocess.Popen(
        [
            python_exe,
            "-m",
            "uvicorn",
            "app.main:app",
            "--host",
            args.host,
            "--port",
            str(args.port),
        ],
        cwd=str(BACKEND_DIR),
        env=env,
    )

    tunnel_proc: subprocess.Popen[str] | None = None
    try:
        if not wait_for_local_server(args.host, args.port):
            raise RuntimeError("Local NEXTRACE server failed to become ready in time.")

        if provider == "cloudflare":
            tunnel_proc, public_url = start_cloudflare_tunnel(args.host, args.port)
            print_live_links(public_url)
        elif provider == "ngrok":
            tunnel_proc, public_url = start_ngrok_tunnel(args.port)
            print_live_links(public_url)
        else:
            print_live_links(f"http://{args.host}:{args.port}")

        while server_proc.poll() is None:
            if tunnel_proc is not None and tunnel_proc.poll() is not None:
                print("[!] Tunnel process exited unexpectedly.")
                break
            time.sleep(0.5)
    except KeyboardInterrupt:
        print("\n[*] Shutting down NEXTRACE...")
    except Exception as exc:
        print(f"\n[ERROR] {exc}")
        return 1
    finally:
        for proc in (tunnel_proc, server_proc):
            if proc is not None and proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()

    return 0


if __name__ == "__main__":
    raise SystemExit(main())

