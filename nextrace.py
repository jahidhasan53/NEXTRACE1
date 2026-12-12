#!/usr/bin/env python3
"""
NEXTRACE Launcher — Kali Linux & Cross-Platform Backend API Tunnel Runner.

Starts the NEXTRACE FastAPI backend on a local port and optionally exposes it
via an auto-generated HTTPS tunnel:
  [01] Ngrok
  [02] CloudFlare Tunnel
  [03] Local Only

All camera and geolocation endpoints strictly enforce explicit user consent.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import re
import secrets
import shutil
import stat
import subprocess
import sys
import tarfile
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent
BACKEND_DIR = ROOT_DIR / "backend"
TOOLS_DIR = ROOT_DIR / ".tools"
LOG_DIR = BACKEND_DIR / "logs"

_CLOUDFLARE_URL_RE = re.compile(r"https://[a-zA-Z0-9-]+\.trycloudflare\.com")
_NGROK_URL_RE = re.compile(r"https://[a-zA-Z0-9.-]+\.ngrok(?:-free)?\.(?:app|io|dev)")

# ANSI terminal palette
_GREEN = "\033[92m"
_CYAN = "\033[96m"
_BLUE = "\033[94m"
_AMBER = "\033[38;5;214m"
_RED = "\033[91m"
_DIM = "\033[90m"
_WHITE = "\033[97m"
_BOLD = "\033[1m"
_RESET = "\033[0m"


def _enable_ansi_colors() -> None:
    if os.name == "nt":
        os.system("")


def print_banner() -> None:
    """Display stylized NEXTRACE ASCII logo and ethical boundary header."""
    banner = (
        f"\n{_CYAN}{_BOLD}"
        "  ███╗   ██╗███████╗██╗  ██╗████████╗██████╗  █████╗  ██████╗███████╗\n"
        "  ████╗  ██║██╔════╝╚██╗██╔╝╚══██╔══╝██╔══██╗██╔══██╗██╔════╝██╔════╝\n"
        "  ██╔██╗ ██║█████╗   ╚███╔╝    ██║   ██████╔╝███████║██║     █████╗  \n"
        "  ██║╚██╗██║██╔══╝   ██╔██╗    ██║   ██╔══██╗██╔══██║██║     ██╔══╝  \n"
        "  ██║ ╚████║███████╗██╔╝ ██╗   ██║   ██║  ██║██║  ██║╚██████╗███████╗\n"
        "  ╚═╝  ╚═══╝╚══════╝╚═╝  ╚═╝   ╚═╝   ╚═╝  ╚═╝╚═╝  ╚═╝ ╚═════╝╚══════╝\n"
        f"{_RESET}"
        f"  {_BLUE}────────────────────────────────────────────────────────────────────{_RESET}\n"
        f"  {_WHITE}Consent-Based Security Testing API & CLI{_RESET}  {_DIM}|{_RESET}  {_AMBER}v1.0.0{_RESET}\n"
        f"  {_DIM}[!] Explicit user consent required. No covert capture allowed.{_RESET}\n"
    )
    print(banner)


def extract_cloudflare_url(text: str) -> str | None:
    """Extract an auto-generated trycloudflare.com HTTPS URL from cloudflared output."""
    match = _CLOUDFLARE_URL_RE.search(text)
    return match.group(0) if match else None


def extract_ngrok_url(text: str) -> str | None:
    """Extract an Ngrok HTTPS URL from stdout or Ngrok API JSON text."""
    match = _NGROK_URL_RE.search(text)
    return match.group(0) if match else None


def _linux_arch() -> str | None:
    machine = platform.machine().lower()
    if machine in {"x86_64", "amd64"}:
        return "amd64"
    if machine in {"aarch64", "arm64"}:
        return "arm64"
    return None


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


def build_runtime_env(port: int) -> dict[str, str]:
    """Build runtime environment variables without hardcoded secrets."""
    env = os.environ.copy()
    env.setdefault("DATABASE_URL", "sqlite:///./nextrace_local_dev.db")
    env.setdefault("ENVIRONMENT", "development")
    env.setdefault("DEBUG", "false")
    env.setdefault(
        "CORS_ORIGINS",
        f"http://127.0.0.1:{port},http://localhost:{port}",
    )
    if not env.get("SECRET_KEY"):
        env["SECRET_KEY"] = secrets.token_urlsafe(48)
    return env


def initialize_database(python_exe: str, env: dict[str, str], log_file) -> None:
    """Run migrations and idempotent seeding; surface useful log context on failure."""
    commands = [
        [python_exe, "-m", "alembic", "upgrade", "head"],
        [
            python_exe,
            "-c",
            (
                "from app.db.session import SessionLocal; "
                "from app.db.init_db import init_db; "
                "db = SessionLocal(); init_db(db); db.close()"
            ),
        ],
    ]
    for command in commands:
        try:
            subprocess.run(
                command,
                cwd=str(BACKEND_DIR),
                env=env,
                stdout=log_file,
                stderr=subprocess.STDOUT,
                check=True,
            )
        except subprocess.CalledProcessError as exc:
            log_file.flush()
            try:
                tail = Path(log_file.name).read_text(encoding="utf-8", errors="replace").splitlines()[-30:]
                details = "\n".join(tail)
            except OSError:
                details = "Unable to read launcher log."
            raise RuntimeError(
                f"Database initialization failed (exit {exc.returncode}). "
                f"See {log_file.name} for the full log.\n{details}"
            ) from exc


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
            time.sleep(0.25)
    return False


def ensure_cloudflared_binary() -> str:
    """Locate cloudflared in PATH/.tools or auto-download on Linux/Kali."""
    existing = shutil.which("cloudflared")
    if existing:
        return existing

    TOOLS_DIR.mkdir(parents=True, exist_ok=True)
    exe_name = "cloudflared.exe" if os.name == "nt" else "cloudflared"
    local_bin = TOOLS_DIR / exe_name
    if local_bin.is_file():
        return str(local_bin)

    system = platform.system().lower()
    arch = _linux_arch()
    if system == "linux" and arch:
        asset = f"cloudflared-linux-{arch}"
        download_url = (
            f"https://github.com/cloudflare/cloudflared/releases/latest/download/{asset}"
        )
        print(f"{_CYAN}[*] Downloading {asset} into .tools/ ...{_RESET}")
        urllib.request.urlretrieve(download_url, local_bin)
        local_bin.chmod(local_bin.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        return str(local_bin)

    raise RuntimeError(
        "cloudflared is not installed on this OS. Download from "
        "https://developers.cloudflare.com/cloudflare-one/connections/connect-networks/downloads/"
    )


def ensure_ngrok_binary() -> str:
    """Locate ngrok in PATH/.tools or auto-download on Linux/Kali."""
    existing = shutil.which("ngrok")
    if existing:
        return existing

    TOOLS_DIR.mkdir(parents=True, exist_ok=True)
    exe_name = "ngrok.exe" if os.name == "nt" else "ngrok"
    local_bin = TOOLS_DIR / exe_name
    if local_bin.is_file():
        return str(local_bin)

    system = platform.system().lower()
    arch = _linux_arch()
    if system == "linux" and arch:
        archive_path = TOOLS_DIR / f"ngrok-linux-{arch}.tgz"
        download_url = (
            f"https://bin.equinox.io/c/bNyj1mQVY4c/ngrok-v3-stable-linux-{arch}.tgz"
        )
        print(f"{_CYAN}[*] Downloading ngrok ({arch}) into .tools/ ...{_RESET}")
        urllib.request.urlretrieve(download_url, archive_path)
        with tarfile.open(archive_path, "r:gz") as tar:
            tar.extract("ngrok", path=TOOLS_DIR)
        archive_path.unlink(missing_ok=True)
        local_bin.chmod(local_bin.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        return str(local_bin)

    raise RuntimeError(
        "ngrok is not installed on this OS. Download from https://ngrok.com/download"
    )


def start_cloudflare_tunnel(host: str, port: int) -> tuple[subprocess.Popen[str], str]:
    """Start a Cloudflare Quick Tunnel and return (process, generated_https_url)."""
    cf_bin = ensure_cloudflared_binary()
    print(f"{_CYAN}[+]{_RESET} Starting cloudflared tunnel ...")
    proc = subprocess.Popen(
        [cf_bin, "tunnel", "--url", f"http://{host}:{port}", "--no-autoupdate"],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        bufsize=1,
    )

    deadline = time.monotonic() + 35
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
    ngrok_bin = ensure_ngrok_binary()
    print(f"{_CYAN}[+]{_RESET} Starting ngrok tunnel ...")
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
            if "authtoken" in out.lower() or "err_ngrok" in out.lower():
                raise RuntimeError(
                    f"Ngrok requires your free authtoken once. Run:\n  {ngrok_bin} config add-authtoken <YOUR_TOKEN>"
                )
            raise RuntimeError(f"ngrok exited unexpectedly.\n{out}")
        api_url = _query_ngrok_api_url()
        if api_url:
            return proc, api_url
        time.sleep(0.4)

    proc.terminate()
    raise RuntimeError("Timed out waiting for Ngrok tunnel URL.")


def select_provider_interactively() -> str:
    """Display interactive tunnel selection menu."""
    print(
        f"  {_WHITE}───────Choose tunnel server───────{_RESET}\n\n"
        f"  {_AMBER}[01]{_RESET} {_AMBER}Ngrok{_RESET}\n"
        f"  {_AMBER}[02]{_RESET} {_AMBER}CloudFlare Tunnel{_RESET}\n"
        f"  {_AMBER}[03]{_RESET} {_AMBER}Local Only{_RESET}\n"
    )
    raw_provider = input(
        f"  {_CYAN}[+] Choose a Port Forwarding option: [Default is 2]{_RESET} "
    ).strip()
    if raw_provider in {"", "2", "02"}:
        return "cloudflare"
    if raw_provider in {"1", "01"}:
        return "ngrok"
    if raw_provider in {"3", "03"}:
        return "local"
    return "cloudflare"


def select_diagnostic_mode_interactively() -> str:
    """Choose the exact browser permission test exposed by this run."""
    print(
        f"  {_WHITE}───────Choose diagnostic mode───────{_RESET}\n\n"
        f"  {_AMBER}[01]{_RESET} Combined Consent Check (Camera + GPS)\n"
        f"  {_AMBER}[02]{_RESET} Camera Permission Check\n"
        f"  {_AMBER}[03]{_RESET} GPS Permission Check\n"
    )
    choice = input(f"  {_CYAN}[+] Choose diagnostic mode [Default 1]: {_RESET}").strip()
    return {"": "combined", "1": "combined", "01": "combined",
            "2": "camera", "02": "camera", "3": "gps", "03": "gps"}.get(choice, "combined")


def poll_diagnostic_events(local_base_url: str, token: str, after: int) -> int:
    """Print only coarse permission results received from the active browser session."""
    url = f"{local_base_url.rstrip('/')}/d/{token}/events?after={after}"
    try:
        with urllib.request.urlopen(url, timeout=1.5) as response:
            payload = json.loads(response.read().decode("utf-8"))
        for event in payload.get("events", []):
            event_id = int(event.get("id", after))
            print(
                f"  {_GREEN}[EVENT]{_RESET} {event.get('event', 'UNKNOWN')} "
                f"{_DIM}{event.get('timestamp', '')}{_RESET}"
            )
            after = max(after, event_id)
        return max(after, int(payload.get("last_id", after)))
    except (urllib.error.URLError, json.JSONDecodeError, TimeoutError, OSError, ValueError):
        return after


def print_live_links(base_url: str, diagnostic_url: str) -> None:
    """Print the visitor-facing diagnostic link and developer API links."""
    clean = base_url.rstrip("/")
    print(
        f"  {_CYAN}[*]{_RESET} {_WHITE}Custom Diagnostic Link:{_RESET} "
        f"{_BOLD}{_GREEN}{diagnostic_url}{_RESET}\n"
        f"  {_CYAN}[*]{_RESET} {_DIM}API Docs : {clean}/docs{_RESET}\n"
        f"  {_CYAN}[*]{_RESET} {_DIM}API Base : {clean}/api/v1{_RESET}\n"
        f"  {_CYAN}[*]{_RESET} {_DIM}ReDoc    : {clean}/redoc{_RESET}\n\n"
        f"  {_CYAN}[*]{_RESET} Waiting for visitor permission results. "
        f"{_BOLD}Press Ctrl + C to exit ...{_RESET}"
    )


def main() -> int:
    _enable_ansi_colors()
    parser = argparse.ArgumentParser(description="NEXTRACE Kali Linux & Backend API Launcher")
    parser.add_argument(
        "--provider",
        choices=["cloudflare", "ngrok", "local"],
        default=None,
        help="Tunnel provider",
    )
    parser.add_argument("--host", default="127.0.0.1", help="Local bind host")
    parser.add_argument("--port", type=int, default=8000, help="Local bind port")
    parser.add_argument("--mode", choices=["combined", "camera", "gps"], default=None)
    parser.add_argument("--label", default=None, help="Optional diagnostic session label")
    args = parser.parse_args()

    print_banner()
    provider = args.provider or select_provider_interactively()
    mode = args.mode or select_diagnostic_mode_interactively()
    label = args.label if args.label is not None else input(
        f"  {_CYAN}[+] Optional session label (press Enter to skip): {_RESET}"
    ).strip()
    diagnostic_token = secrets.token_urlsafe(32)
    python_exe = resolve_backend_python()
    env = build_runtime_env(args.port)
    env["NEXTRACE_DIAGNOSTIC_TOKEN"] = diagnostic_token
    env["NEXTRACE_DIAGNOSTIC_MODE"] = mode
    env["NEXTRACE_DIAGNOSTIC_LABEL"] = label or "NEXTRACE session"

    LOG_DIR.mkdir(parents=True, exist_ok=True)
    log_path = LOG_DIR / "launcher.log"

    server_proc: subprocess.Popen[str] | None = None
    tunnel_proc: subprocess.Popen[str] | None = None

    with open(log_path, "a", encoding="utf-8") as log_file:
        try:
            print(f"\n  {_CYAN}[+]{_RESET} Starting NEXTRACE API server ...")
            initialize_database(python_exe, env, log_file)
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
                stdout=log_file,
                stderr=subprocess.STDOUT,
                text=True,
            )

            if not wait_for_local_server(args.host, args.port):
                raise RuntimeError(
                    f"Local NEXTRACE API server failed to start. Check {log_path}"
                )

            if provider == "cloudflare":
                tunnel_proc, public_url = start_cloudflare_tunnel(args.host, args.port)
            elif provider == "ngrok":
                tunnel_proc, public_url = start_ngrok_tunnel(args.port)
            else:
                public_url = f"http://{args.host}:{args.port}"

            diagnostic_url = f"{public_url.rstrip('/')}/d/{diagnostic_token}"
            print_live_links(public_url, diagnostic_url)
            poll_base_url = f"http://127.0.0.1:{args.port}"
            last_event_id = 0

            while server_proc.poll() is None:
                last_event_id = poll_diagnostic_events(
                    poll_base_url, diagnostic_token, last_event_id
                )
                if tunnel_proc is not None and tunnel_proc.poll() is not None:
                    print(f"\n  {_RED}[!] Tunnel process exited unexpectedly.{_RESET}")
                    break
                time.sleep(0.5)
        except KeyboardInterrupt:
            print(f"\n  {_AMBER}[*] Shutting down NEXTRACE...{_RESET}")
        except Exception as exc:
            print(f"\n  {_RED}[ERROR] {exc}{_RESET}")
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
