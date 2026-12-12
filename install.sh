#!/usr/bin/env bash
set -euo pipefail

# NEXTRACE Installer (Kali Linux / Debian / Ubuntu)
# Installs backend virtualenv, frontend production bundle, and auto-installs
# cloudflared into local .tools/ when missing.

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BACKEND_DIR="$ROOT_DIR/backend"
FRONTEND_DIR="$ROOT_DIR/frontend"
TOOLS_DIR="$ROOT_DIR/.tools"

echo "============================================================"
echo "  NEXTRACE Installer (Kali Linux / Debian / Ubuntu)"
echo "============================================================"

if ! command -v python3 >/dev/null 2>&1; then
  echo "[!] python3 is required. Install with: sudo apt update && sudo apt install -y python3 python3-venv python3-pip"
  exit 1
fi

if ! command -v npm >/dev/null 2>&1; then
  echo "[!] Node.js & npm are required to build the frontend UI."
  echo "    Install on Kali Linux: sudo apt update && sudo apt install -y nodejs npm"
  exit 1
fi

echo "[*] Setting up Python virtual environment in backend/.venv ..."
python3 -m venv "$BACKEND_DIR/.venv"
"$BACKEND_DIR/.venv/bin/pip" install --upgrade pip
"$BACKEND_DIR/.venv/bin/pip" install -r "$BACKEND_DIR/requirements.txt"

echo "[*] Installing frontend dependencies and building SPA bundle ..."
cd "$FRONTEND_DIR"
npm install
npm run build

mkdir -p "$TOOLS_DIR"
ARCH="$(uname -m)"
if [ "$ARCH" = "x86_64" ] || [ "$ARCH" = "amd64" ]; then
  CF_ASSET="cloudflared-linux-amd64"
elif [ "$ARCH" = "aarch64" ] || [ "$ARCH" = "arm64" ]; then
  CF_ASSET="cloudflared-linux-arm64"
else
  CF_ASSET=""
fi

if ! command -v cloudflared >/dev/null 2>&1 && [ ! -x "$TOOLS_DIR/cloudflared" ] && [ -n "$CF_ASSET" ]; then
  if command -v curl >/dev/null 2>&1; then
    echo "[*] Downloading cloudflared ($CF_ASSET) into .tools/ ..."
    curl -fsSL "https://github.com/cloudflare/cloudflared/releases/latest/download/$CF_ASSET" -o "$TOOLS_DIR/cloudflared"
    chmod +x "$TOOLS_DIR/cloudflared"
  fi
fi

chmod +x "$ROOT_DIR/run.sh" "$ROOT_DIR/nextrace.py" || true

echo "============================================================"
echo "[+] Installation complete! Launch with: bash run.sh"
echo "============================================================"
