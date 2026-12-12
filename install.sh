#!/usr/bin/env bash
set -euo pipefail

# NEXTRACE Kali Linux / Debian Installer
# Sets up Python virtual environment, backend packages, frontend production build,
# and verifies optional tunnel tools (cloudflared / ngrok).

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BACKEND_DIR="$ROOT_DIR/backend"
FRONTEND_DIR="$ROOT_DIR/frontend"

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

echo "[*] Creating Python virtual environment in backend/.venv ..."
python3 -m venv "$BACKEND_DIR/.venv"
"$BACKEND_DIR/.venv/bin/pip" install --upgrade pip
"$BACKEND_DIR/.venv/bin/pip" install -r "$BACKEND_DIR/requirements.txt"

echo "[*] Installing frontend dependencies and building SPA bundle ..."
cd "$FRONTEND_DIR"
npm install
npm run build

echo "[*] Checking tunnel providers ..."
if command -v cloudflared >/dev/null 2>&1; then
  echo "[+] cloudflared detected: $(command -v cloudflared)"
else
  echo "[i] cloudflared not found. To install Option [1] Cloudflare on Kali Linux (amd64):"
  echo "    curl -fsSL https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-amd64.deb -o /tmp/cloudflared.deb && sudo dpkg -i /tmp/cloudflared.deb"
fi

if command -v ngrok >/dev/null 2>&1; then
  echo "[+] ngrok detected: $(command -v ngrok)"
else
  echo "[i] ngrok not found. To install Option [2] Ngrok on Kali Linux:"
  echo "    https://ngrok.com/download (then run: ngrok config add-authtoken <TOKEN>)"
fi

chmod +x "$ROOT_DIR/run.sh" "$ROOT_DIR/nextrace.py" || true

echo "============================================================"
echo "[+] Installation complete! Launch with: bash run.sh"
echo "============================================================"

