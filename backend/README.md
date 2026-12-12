# NEXTRACE Backend — Setup, Authentication & Security Guide

## Windows 10/11 Development Setup

```powershell
cd "d:\NEXTRACE Development\NEXTRACE\backend"
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
```

> **Note:** On Windows systems where the `python` alias points to Microsoft Store, invoke the installed Python interpreter explicitly or via `py -3`.

### Run Database Migrations & Server

```powershell
alembic upgrade head
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Interactive OpenAPI docs:
- Swagger UI: `http://127.0.0.1:8000/docs`
- ReDoc: `http://127.0.0.1:8000/redoc`

### Run Automated Tests (Windows PowerShell)

```powershell
cd "d:\NEXTRACE Development\NEXTRACE\backend"
python -m pytest -v
```

---

## Authentication Architecture

NEXTRACE uses a hybrid **short-lived Bearer JWT access token** + **rotating HttpOnly refresh-token cookie** model:

1. **Password Hashing**: `Argon2id` (`time_cost=3`, `memory_cost=65536`, `parallelism=4`) with complexity validation (12–128 chars, upper/lower/digit/special, no username/email substring) and constant-time dummy verification for unknown accounts.
2. **Access Token (JWT)**:
   - Short-lived (`ACCESS_TOKEN_EXPIRE_MINUTES=15`).
   - Signed with `HS256`/`HS384`/`HS512`, enforcing `iss`, `aud`, `exp`, `nbf`, `iat`, `jti`, `typ="access"`, and `ver` (`user.token_version`).
   - Contains **only** non-sensitive claims (`sub` UUID, `jti`, `ver`, `roles`). Never stores passwords or sensitive personal data.
   - Sent by clients in `Authorization: Bearer <access_token>` (kept in memory in frontend clients—never persisted in `localStorage`).
3. **Refresh Token Lifecycle & Rotation**:
   - Stored server-side in `refresh_sessions` as a **SHA-256 hash** alongside `family_id`, `token_jti`, `expires_at`, and revocation metadata.
   - Every `POST /api/v1/auth/refresh` atomically marks the presented session `rotated` (`UPDATE ... WHERE id = :id AND is_revoked = false`) and issues a new refresh token in the same `family_id`.
   - **Reuse Detection**: Presenting an already-rotated or revoked refresh token immediately revokes the entire `family_id`, logs an `AuditLog` entry, and records a high-severity `SecurityEvent`.
4. **Session Invalidation**:
   - `POST /api/v1/auth/logout` revokes the current refresh session (or all sessions with `{"all_sessions": true}`) and clears cookies.
   - `POST /api/v1/auth/change-password` and `POST /api/v1/auth/reset-password` increment `user.token_version` (immediately invalidating existing access tokens) and revoke all active refresh sessions.

---

## Cookie & CSRF Protection

| Environment | `COOKIE_SECURE` | `COOKIE_SAMESITE` | Transport |
| :--- | :--- | :--- | :--- |
| `development` / `testing` | `false` (default unless overridden) | `lax` | Local HTTP (`localhost`) |
| `production` | `true` (enforced at startup) | `lax` (or `strict`/`none` with HTTPS) | HTTPS required |

- **Refresh Cookie (`nextrace_refresh_token`)**: `HttpOnly=True`, `Path=/api/v1/auth` — inaccessible to browser JavaScript.
- **CSRF Cookie (`nextrace_csrf_token`)**: `HttpOnly=False`, `Path=/` — double-submit token checked on cookie-authenticated `POST /api/v1/auth/refresh` and `POST /api/v1/auth/logout` via the `X-CSRF-Token` header using constant-time comparison.

---

## Role-Based Access Control (RBAC)

- **Roles**: `ADMIN`, `USER` (seeded idempotently via `app.db.init_db`).
- **Default-Deny Dependencies** (`app/dependencies/auth.py`):
  - `get_current_user` / `require_authenticated_user`: Validates Bearer JWT, active DB status, and `token_version`.
  - `require_role(...)` / `require_admin`: Enforces role membership (`403 Forbidden` on insufficient privileges).
  - `verify_resource_ownership(...)`: Prevents Insecure Direct Object Reference (IDOR) cross-user access.
- Public registration (`POST /api/v1/auth/register`) forbids extra fields (`extra="forbid"`) and always assigns only the `USER` role.

---

## User Management & Account Statuses

### Self-Service Endpoints (`/api/v1/users/me`)
- `GET /api/v1/users/me` — View own profile (excludes password hashes and internal token metadata).
- `PATCH /api/v1/users/me` — Update `full_name` or `username` only (`extra="forbid"` blocks mass assignment of `roles`, `status`, or privileges).
- `POST /api/v1/users/me/change-email` — Verifies `current_password`, enforces uniqueness, and generates a single-use SHA-256 hashed verification token.
- `POST /api/v1/users/me/change-email/confirm` — Confirms the email change token and marks `is_verified=true`.

### Administrative Endpoints (`ADMIN` Role Required)
- `GET /api/v1/users/` — Search (`username`/`email`), filter (`role`, `status`), sort (`created_at` `asc`/`desc`), and paginate (`page_size <= 100`).
- `GET /api/v1/users/{user_id}` — View user details.
- `PATCH /api/v1/users/{user_id}` — Update `full_name`, `is_verified`, or `status`.
- `POST /api/v1/users/{user_id}/activate` — Restore `status="active"` and clear temporary lockouts.
- `POST /api/v1/users/{user_id}/deactivate` — Set `status="inactive"`, revoke all refresh sessions, and increment `token_version`.
- `POST /api/v1/users/{user_id}/revoke-sessions` — Invalidate all access and refresh sessions immediately.
- `GET /api/v1/users/roles`, `POST /api/v1/users/{user_id}/roles`, `DELETE /api/v1/users/{user_id}/roles/{role_name}` — Manage RBAC roles while preventing removal or deactivation of the last active `ADMIN`.

### Account Status Lifecycle
Supported account statuses: `active`, `inactive`, `suspended`, `pending_verification`, and temporary `locked` cooldown. Only `active` accounts with `is_active=true` may authenticate or call protected endpoints.

### Admin API Examples (PowerShell)
```powershell
$headers = @{ Authorization = "Bearer $adminAccessToken" }

# List active standard users
Invoke-RestMethod -Method Get -Uri "http://127.0.0.1:8000/api/v1/users/?role=USER&status=active&page=1&page_size=20" -Headers $headers

# Assign ADMIN role
Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:8000/api/v1/users/$userId/roles" `
  -Headers $headers -ContentType "application/json" -Body '{"role_name":"ADMIN"}'
```

---

## Testing Session Management (`/api/v1/sessions`)

### Session Lifecycle & State Transitions
Allowed states: `CREATED`, `ACTIVE`, `COMPLETED`, `CANCELLED`, `EXPIRED`.

- `CREATED` → `ACTIVE` via `POST /api/v1/sessions/{session_id}/start` (sets `started_at` and `expires_at`)
- `CREATED` / `ACTIVE` → `CANCELLED` via `PATCH /api/v1/sessions/{session_id}` (`{"status": "CANCELLED"}`)
- `ACTIVE` → `COMPLETED` via `POST /api/v1/sessions/{session_id}/end` (or `PATCH` `{"status": "COMPLETED"}` when started)
- `CREATED` / `ACTIVE` → `EXPIRED` automatically once `expires_at <= now` or via `POST /api/v1/sessions/cleanup-expired` (Admin only)

Terminal states (`COMPLETED`, `CANCELLED`, `EXPIRED`) cannot be restarted or modified, and `CREATED` sessions cannot be ended directly (`409 Conflict`).

### Ownership Security
- Ownership (`user_id`) is derived strictly from the authenticated JWT user (client-supplied `user_id` is rejected via `extra="forbid"`).
- Users can only read, update, start, end, or delete their own sessions (`403 Forbidden` on cross-user IDOR).
- Administrators inspecting or deleting another user's session must explicitly supply `admin_purpose` (logged to `audit_logs`).

### Session Limits & Configuration
- `MAX_ACTIVE_SESSIONS_PER_USER` (default `3`) — enforced atomically under concurrency (`SELECT ... FOR UPDATE` on PostgreSQL, per-user lock on SQLite).
- `DEFAULT_SESSION_DURATION_MINUTES` (default `60`)
- `MAX_SESSION_DURATION_MINUTES` (default `240`)

---

## Consent-Based Camera & GPS Permission Testing

### Session-Scoped & Convenience Endpoints
- `POST /api/v1/sessions/{session_id}/permission-events` — Record `CAMERA` or `GPS` permission event (`REQUESTED`, `GRANTED`, `DENIED`, `DISMISSED`, `UNAVAILABLE`, `TIMEOUT`, `REVOKED`, `STOPPED`, `CLEARED`, `ERROR`) on an `ACTIVE` owned session.
- `GET /api/v1/sessions/{session_id}/permission-events` — Paginated event history with optional `permission_type` and `event_type` filters.
- `POST /api/v1/camera/permission-event`, `GET /api/v1/camera/status`, `POST /api/v1/camera/stop`
- `POST /api/v1/location/permission-event`, `GET /api/v1/location/status`, `POST /api/v1/location/clear`

### Privacy & Security Guarantees
- Explicit `consent_given=true` and `user_initiated=true` are enforced on every permission event.
- Strict metadata allowlist blocks raw images, video blobs, `data:` URLs, and precise GPS coordinates (`latitude`, `longitude`, `coords`, etc.).
- Duplicate events with the same `(session_id, client_event_id)` are rejected (`409 Conflict`).

---

## Audit Logs, Security Events & Reports

### Audit & Security Monitoring
- `GET /api/v1/audit/` & `GET /api/v1/audit/{log_id}` — Immutable audit trail (standard users see only their own events; `ADMIN` views all with filtering). Sensitive keys are automatically redacted.
- `GET /api/v1/security/events`, `GET /api/v1/security/events/{event_id}`, `PATCH /api/v1/security/events/{event_id}` — Admin-only security event triage (`open`, `investigating`, `resolved`, `dismissed`).

### Analytics & Compliance Reports
- `GET /api/v1/reports/summary` — User-scoped or admin-scoped session, permission, and security summary with date-range filtering.
- `GET /api/v1/reports/sessions` — Session status/scope distribution and average duration statistics.
- `GET /api/v1/reports/security` — Admin-only security and audit outcome summary.

---

## API Authentication Examples


### Register
```powershell
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/api/v1/auth/register `
  -ContentType "application/json" `
  -Body '{"username":"alice_sec","email":"alice@example.com","password":"Strong!Pass#2026"}'
```

### Login & Call `/me`
```powershell
$login = Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/api/v1/auth/login `
  -SessionVariable webSession `
  -ContentType "application/json" `
  -Body '{"identifier":"alice@example.com","password":"Strong!Pass#2026"}'

Invoke-RestMethod -Method Get -Uri http://127.0.0.1:8000/api/v1/auth/me `
  -Headers @{ Authorization = "Bearer $($login.access_token)" }
```

