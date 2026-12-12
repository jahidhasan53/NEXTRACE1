# NEXTRACE — Consent-Based Cybersecurity Testing API & CLI

**NEXTRACE** is a modular, consent-based cybersecurity testing and monitoring **FastAPI + PostgreSQL/SQLAlchemy 2.0 + Alembic** backend with a **Kali Linux / cross-platform CLI tunnel launcher** (`Cloudflare Tunnel` / `Ngrok`).

---

## Core Ethical & Security Principles

- **Explicit User Consent Only**: All Camera (`MediaDevices`) and GPS (`Geolocation`) permission events require explicit user consent (`consent_given=true`, `user_initiated=true`).
- **Zero Covert Collection**: No silent camera activation, no raw image storage, and no precise GPS coordinates stored by default.
- **Zero Hardcoded Secrets**: Runtime secrets and DB settings use environment variables (`.env` and `*.db` are excluded in `.gitignore`).

---

## Kali Linux Quick Start (`bash run.sh`)

```bash
git clone https://github.com/jahidhasan53/NEXTRACE1.git
cd NEXTRACE1
bash install.sh
bash run.sh
```

Interactive tunnel and diagnostic selection:
```text
───────Choose tunnel server───────
[01] Ngrok
[02] CloudFlare Tunnel
[03] Local Only

───────Choose diagnostic mode───────
[01] Combined Consent Check (Camera + GPS)
[02] Camera Permission Check
[03] GPS Permission Check
```

NEXTRACE prints a one-run, unguessable custom link (`/d/<token>`). Opening it displays the branded permission page and starts only the selected browser permission check. Camera preview stays in the browser and is stopped when the visitor presses Stop or leaves the page. GPS coordinates are discarded in the browser; only coarse permission outcomes are shown in the local terminal. The link token becomes invalid when the launcher process exits. Browser permission prompts are controlled by the browser and require HTTPS (Cloudflare/Ngrok) or localhost. `Local Only` is intended for testing on the same machine.

On Kali Linux (`amd64` / `arm64`), if `cloudflared` or `ngrok` is not yet installed, `install.sh` / `nextrace.py` downloads the official binary automatically into `.tools/` and outputs the live HTTPS API documentation URL (`/docs`, `/redoc`, `/api/v1`).

---

## Windows Local Setup

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
cd ..
python nextrace.py --provider local
```

---

## Running Automated Tests

```bash
cd backend
python3 -m pytest -v
```

---

## Open Source & Contributions

See [CONTRIBUTING.md](CONTRIBUTING.md) and [LICENSE](LICENSE).
