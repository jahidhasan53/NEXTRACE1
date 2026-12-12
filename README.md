# NEXTRACE — Consent-Based Security Testing Platform

**NEXTRACE** is an open-source, consent-based browser permission & security testing platform built with **FastAPI (Python)** and **React + TypeScript + Vite + Tailwind CSS**.

It runs out of the box on **Kali Linux** (as well as Debian/Ubuntu and Windows) with an interactive CLI launcher supporting **Cloudflare Tunnel** and **Ngrok** to generate a live HTTPS link on demand.

---

## Core Ethical & Security Principles

- **Explicit User Consent Only**: All Camera (`MediaDevices`) and GPS (`Geolocation`) checks require explicit user confirmation and manual button click.
- **Zero Covert Capture**: No automatic camera activation, no photo/frame upload, no continuous GPS tracking, and no precise coordinate storage by default.
- **Zero Phishing / Credential Harvesting**: Transparent NEXTRACE diagnostics UI only.
- **Zero Hardcoded Secrets**: Runtime secrets and DB settings use environment variables (`.env` and `*.db` are excluded in `.gitignore`).

---

## Kali Linux Quick Start (Auto Link Generator)

### 1. Clone & Install
```bash
git clone https://github.com/<your-username>/NEXTRACE.git
cd NEXTRACE
bash install.sh
```

### 2. Launch & Choose Tunnel (`1. Cloudflare` or `2. Ngrok`)
```bash
bash run.sh
```
Or non-interactively:
```bash
python3 nextrace.py --provider cloudflare
# or
python3 nextrace.py --provider ngrok
```

Interactive terminal menu:
```text
---- Choose tunnel server ----
[01] Ngrok
[02] CloudFlare Tunnel
[03] Local Only

---- Choose consent diagnostic mode ----
[01] Combined Consent Check (Camera + GPS)
[02] Camera Permission Check
[03] GPS Permission Check
```

On Kali Linux (`amd64` / `arm64`), if `cloudflared` or `ngrok` is not yet installed, `install.sh` / `nextrace.py` automatically downloads the official binary into `.tools/` and generates a fresh HTTPS link automatically.

Every run automatically generates a fresh HTTPS URL and serves:
- `/` & `/consent` — **Public Consent-Based Permission Verification Page** (Camera & GPS diagnostics)
- `/login` & `/dashboard` — **Operator Security Dashboard** (Sessions, Audit Trail, Security Events, Reports, User Management)
- `/docs` — **FastAPI Swagger OpenAPI Documentation**

---

## Tunnel Provider Prerequisites on Kali Linux

- **Option 1 — Cloudflare (`cloudflared`)** (no account required for quick tunnels):
  ```bash
  curl -fsSL https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-amd64.deb -o /tmp/cloudflared.deb
  sudo dpkg -i /tmp/cloudflared.deb
  ```
- **Option 2 — Ngrok (`ngrok`)**:
  ```bash
  # Install ngrok and configure your free authtoken once:
  ngrok config add-authtoken <YOUR_NGROK_TOKEN>
  ```

---

## Windows Local Setup

```powershell
# Backend
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt

# Frontend production bundle
cd ..\frontend
npm install
npm run build

# Run launcher (supports --provider cloudflare / ngrok / local)
cd ..
python nextrace.py
```

---

## Running Automated Tests

```bash
cd backend
python3 -m pytest -v
```

---

## Open Source & Contributions

This repository is structured for public GitHub collaboration. See [CONTRIBUTING.md](CONTRIBUTING.md) before opening a Pull Request, and [LICENSE](LICENSE) for MIT licensing terms.
