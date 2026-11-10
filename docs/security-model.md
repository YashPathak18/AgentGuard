# AgentGuard AI — Security Model Specification

## 1. Trust Boundaries
- **External Users**: Untrusted clients authenticated via Argon2id hashed credentials, short-lived JWT access tokens, and HttpOnly cookies.
- **External Agents & Tools**: Authenticated through scoped API keys (`ag_live_*`).
- **Database Engine**: Persistent store enforcing row-level foreign-key integrity, advisory locking for hash-chain serialization, and database triggers for audit immutability.

## 2. Authentication and Revocation
- **Password Storage**: Argon2id with 19 MiB memory cost, 2 iterations, 1 parallelism.
- **Token Invalidation**: Every user record holds a monotonic `token_version`. Logout or security resets increment this version, immediately invalidating any active JWT access/refresh tokens bearing the stale version.
- **Login Throttling**: Sliding window rate limiter rejects brute-force attempts with HTTP 429.

## 3. Multi-Tenancy & Authorization
- **Tenant Isolation**: Every project resource lookup enforces project membership. Non-members receive HTTP 404 (Not Found) rather than 403 (Forbidden) to prevent resource existence enumeration.
- **Role Permissions**:
  - `admin`: Platform-level administrator.
  - `owner`: Full project management, member addition/removal, API key lifecycle.
  - `editor`: Can create/manage resources within project; cannot alter members or project settings.
  - `viewer`: Read-only access. Any creation or modification attempt yields HTTP 403 (Forbidden).

## 4. Cryptographic Audit Chain
Each mutation executes inside a transaction acquiring `pg_advisory_xact_lock(74294242)`.
Preimage:
`prev_hash | sequence_number | timestamp_iso | actor_type | actor_id | action | target_type | target_id | canonical_json(payload)`
Hash: SHA-256 digest of preimage.
Database Trigger: Prohibits UPDATE and DELETE operations.
Verification: Sequential traversal via `/api/v1/audit/verify`.
