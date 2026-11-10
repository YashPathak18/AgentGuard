# AgentGuard AI — Architecture Specification

AgentGuard AI is a production-oriented AI agent evaluation (EvalForge) and runtime security gateway platform.

## 1. System Structure

Modular monolith organized by domain:
- **Core Platform**: Configuration (`pydantic-settings`), Async Database Engine (`SQLAlchemy 2.0` + `asyncpg`), Structured Logging with Secret Redaction (`structlog`), RFC 7807 Problem Details error handling, Request ID tracing middleware, Keyset pagination.
- **Identity & Access Management**: Argon2id password hashing, JWT access tokens (15-min), HttpOnly refresh token cookies (7-day), `token_version` invalidation, first-user admin bootstrapping, rate-limited login throttling.
- **Projects & Multi-Tenancy**: Project-scoped isolation. Role-Based Access Control (`owner`, `editor`, `viewer`, `admin`). Cross-tenant requests return HTTP 404 to prevent resource existence enumeration.
- **API Key Management**: High-entropy keys prefixed with `ag_live_`, stored strictly as SHA-256 digests, scoped permissions.
- **Cryptographic Audit Trail**: Monotonically sequenced hash chain (`SHA-256`), protected by transactional advisory locking and database-level UPDATE/DELETE triggers.
- **EvalForge & Execution Engine** (Phases 2–4): Deterministic evaluation runner, test execution tracking, accuracy and pass^k reliability metrics.
- **Runtime Security Gateway** (Phases 5–6): In-flight tool invocation interception, declarative policy evaluation, untrusted output taint tracking, human-in-the-loop approvals.
- **CI/CD Regression Gates & Dashboard** (Phases 7–8): Automated gate evaluations and Next.js management interface.

## 2. Directory Layout (Section 7)

```
AgentGuard/
├── backend/
│   ├── alembic/
│   ├── alembic.ini
│   ├── app/
│   │   ├── core/
│   │   └── modules/
│   │       ├── identity/
│   │       ├── projects/
│   │       └── audit/
│   ├── pyproject.toml
├── docs/
├── scripts/
│   ├── tasks.py
│   └── verify_phase1.py
├── .env.example
├── .gitignore
├── README.md
└── PROJECT_STATE.md
```
