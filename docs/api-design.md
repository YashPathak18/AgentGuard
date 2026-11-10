# AgentGuard AI — API Design Specification

All APIs follow REST conventions, prefixed by `/api/v1` (except system health endpoints). Errors return RFC 7807 `application/problem+json`.

## 1. System Endpoints
- `GET /health/live`: Liveness check. Returns `{"status": "ok"}` (200).
- `GET /health/ready`: Readiness check. Verifies database connectivity. Returns `{"status": "ready", "database": "connected"}` (200) or 503 on database failure.
- `GET /version`: Platform and Phase metadata.

## 2. Authentication & Identity (`/api/v1/auth`)
- `POST /register`: Registers a user (`email`, `password`, `full_name`). First user registered becomes system administrator (`is_admin=True`). Subsequent users are standard users.
- `POST /login`: Authenticates with email and password. Returns JWT access token (15 min) and sets HttpOnly cookie `refresh_token` (7 days). Throttled after consecutive failures.
- `POST /refresh`: Exchanges valid HttpOnly refresh cookie for a new access token. Validates `token_version`.
- `POST /logout`: Revokes session by incrementing user's `token_version` and clears the refresh cookie.
- `GET /me`: Returns profile of the currently authenticated user.

## 3. Projects (`/api/v1/projects`)
- `POST /`: Creates a new project. Caller automatically assigned `owner` role.
- `GET /`: Lists projects the caller is a member of (or all if platform admin).
- `GET /{project_id}`: Returns project details. Returns 404 if caller is not a member (foreign-tenant isolation).
- `PATCH /{project_id}`: Updates project name or description (`owner`/`admin` required).
- `DELETE /{project_id}`: Deletes project (`owner`/`admin` required).
- `GET /{project_id}/members`: Lists project members.
- `POST /{project_id}/members`: Adds a member (`user_id`/`email`, `role`, `can_approve`).
- `DELETE /{project_id}/members/{user_id}`: Removes a member.

## 4. API Keys (`/api/v1/projects/{project_id}/api-keys`)
- `POST /`: Generates scoped API key. Returns raw key (`ag_live_*`) once.
- `GET /`: Lists active and expired API keys (raw key omitted, prefix only).
- `DELETE /{key_id}`: Revokes API key.
- `GET /{project_id}/verify-key`: Validates API key via `X-API-Key` header.

## 5. Audit Trail (`/api/v1`)
- `GET /audit-events`: Lists chronological audit log entries for a project.
- `GET /audit/verify`: Performs complete cryptographic verification of the audit log hash chain.
