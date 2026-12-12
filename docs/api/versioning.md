# NEXTRACE API Versioning Guidelines

- All backend endpoints are mounted under `/api/v1/` (configured via `API_V1_PREFIX` in `backend/app/core/config.py`).
- Interactive OpenAPI documentation will be exposed at `/api/v1/docs` when enabled in development.
- Breaking contract changes must introduce a new version namespace (e.g., `/api/v2/`) rather than mutating existing `v1` schemas.

