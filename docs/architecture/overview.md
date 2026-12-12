# NEXTRACE Architecture Overview

## Separation of Concerns

NEXTRACE uses a decoupled full-stack layout:

- **Frontend (`frontend/`)**: React + TypeScript + Vite SPA styled with Tailwind CSS. Communicates exclusively with the backend REST API under `/api/v1/`.
- **Backend (`backend/`)**: Python FastAPI service structured into clean layers:
  - `api/v1/endpoints/`: HTTP routing and request/response handling.
  - `schemas/`: Pydantic request and response validation models.
  - `services/`: Business logic and orchestration.
  - `repositories/`: Data access abstraction over SQLAlchemy sessions.
  - `models/`: SQLAlchemy ORM table definitions.
  - `core/`: Application settings, security helpers, and configuration.
  - `db/`: Database engine, base metadata, and session lifecycle.
  - `middleware/` & `dependencies/`: Cross-cutting concerns and FastAPI dependencies.
- **Database (`database/`)**: Standalone SQL schemas and seed scripts for PostgreSQL, complemented by Alembic migrations in `backend/migrations/`.

## Consent & Security Boundaries

NEXTRACE is strictly a **consent-based** cybersecurity testing and monitoring platform:

- Camera and media device access requires explicit browser `MediaDevices` permission prompts.
- Geolocation / GPS access requires explicit browser `Geolocation` permission prompts.
- Covert sensor activation, hidden telemetry collection, phishing links, and credential harvesting are strictly prohibited.
- All credentials, database URLs, and secrets must be supplied via environment variables and never hardcoded.

## Future Containerization

Frontend and backend remain independent directories so `Dockerfile` definitions and a root `docker-compose.yml` (with PostgreSQL) can be added cleanly without restructuring the codebase.

