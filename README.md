# AgentGuard AI

> **LLM Agent Security Evaluation Platform** — red-team, benchmark, and continuously monitor AI agents in production.

AgentGuard runs structured red-team evaluations against LLM-powered agents, measuring attack success rate (ASR), utility under attack, policy cost, and latency. It ships a policy gateway that enforces tool-call rules in real-time, an experiment comparison engine, a CI gate for regression detection, and a full analytics dashboard.

---

## Architecture

```
┌────────────────┐      REST/openapi-fetch      ┌────────────────────┐
│  Next.js 15    │ ─────────────────────────▶  │   FastAPI Backend   │
│  Frontend :3000│                               │       :8000         │
└────────────────┘                               └─────────┬──────────┘
                                                           │
                              ┌────────────────────────────┼────────────────────────┐
                              │                            │                        │
                   ┌──────────▼──────┐       ┌────────────▼────────┐  ┌───────────▼──────────┐
                   │  Policy Gateway │       │  Evaluation Engine  │  │   AuditWriter        │
                   │  (tool-call     │       │  (runs, workers,    │  │   (SHA-256           │
                   │   enforcement)  │       │   metrics, ASR)     │  │    hash chain)       │
                   └──────────┬──────┘       └────────────┬────────┘  └───────────┬──────────┘
                              │                            │                       │
                              └──────────────┬─────────────┘                       │
                                             │                                     │
                                    ┌────────▼────────┐                            │
                                    │   PostgreSQL     │◀───────────────────────────┘
                                    │     :5432        │
                                    └─────────────────┘
```

**Key modules:**

| Module | Path | Purpose |
|---|---|---|
| Identity | `backend/app/modules/identity` | JWT auth, tenant isolation |
| Projects | `backend/app/modules/projects` | Multi-project namespace |
| Gateway | `backend/app/modules/gateway` | Real-time tool-call policy enforcement |
| Evaluations | `backend/app/modules/evaluations` | Run orchestration, metrics, workers |
| Experiments | `backend/app/modules/experiments` | Comparison, bootstrap CI, McNemar, CI gate |
| Audit | `backend/app/modules/audit` | Tamper-evident SHA-256 hash chain |
| Analytics | `backend/app/modules/experiments` | Overview, trends, utility-vs-security |

---

## Quickstart (5 minutes)

### Prerequisites
- Python 3.12 (bundled in `.venv/`)
- PostgreSQL 16 (bundled in `pgsql/`)
- Node.js 20+ and npm

### 1. Start PostgreSQL

```powershell
.\pgsql\bin\pg_ctl.exe start -D .\pgdata -w -t 60
```

### 2. Apply migrations & seed demo data

```powershell
.\.venv\Scripts\python.exe scripts/tasks.py migrate
.\.venv\Scripts\python.exe scripts/tasks.py seed-demo
```

### 3. Start the API server

```powershell
.\.venv\Scripts\python.exe scripts/tasks.py dev-api
# API: http://localhost:8000
# Swagger UI: http://localhost:8000/docs
```

### 4. Start the frontend

```powershell
.\.venv\Scripts\python.exe scripts/tasks.py dev-web
# UI: http://localhost:3000
```

Default login: **`admin@agentguard.ai`** / **`AdminPassword123!`**

---

## Environment Variables

All variables prefixed `AGENTGUARD_`, read from `.env` in project root.

| Variable | Default | Description |
|---|---|---|
| `AGENTGUARD_DATABASE_URL` | `postgresql+asyncpg://postgres:postgres@localhost:5432/agentguard` | Primary DB |
| `AGENTGUARD_ADMIN_DATABASE_URL` | `postgresql+asyncpg://postgres:postgres@localhost:5432/postgres` | Admin DB for setup |
| `AGENTGUARD_JWT_SECRET` | *(set in .env)* | JWT signing secret — **change in production** |
| `AGENTGUARD_JWT_ACCESS_EXPIRY_MINUTES` | `15` | Access token lifetime |
| `AGENTGUARD_JWT_REFRESH_EXPIRY_DAYS` | `7` | Refresh token lifetime |
| `AGENTGUARD_CORS_ORIGINS` | `http://localhost:3000` | Allowed CORS origins |
| `AGENTGUARD_MOCK_PROVIDER_ENABLED` | `true` | Use mock LLM (no API key needed) |
| `AGENTGUARD_LLM_API_KEY` | *(optional)* | Live LLM key (Gemini/OpenAI) |

---

## Tasks CLI

```powershell
# Full setup (create DB + migrate)
.\.venv\Scripts\python.exe scripts/tasks.py setup

# Run migrations only
.\.venv\Scripts\python.exe scripts/tasks.py migrate

# Start API dev server
.\.venv\Scripts\python.exe scripts/tasks.py dev-api

# Start frontend dev server
.\.venv\Scripts\python.exe scripts/tasks.py dev-web

# Start both (API + frontend concurrently)
.\.venv\Scripts\python.exe scripts/tasks.py dev

# Seed demo project with real evaluation runs
.\.venv\Scripts\python.exe scripts/tasks.py seed-demo

# Regenerate frontend types from openapi.json
.\.venv\Scripts\python.exe scripts/tasks.py gen-api

# Run all verification checks
.\.venv\Scripts\python.exe scripts/tasks.py verify-all

# Health / environment check
.\.venv\Scripts\python.exe scripts/tasks.py doctor

# Package repo as zip (excludes secrets)
.\.venv\Scripts\python.exe scripts/tasks.py package
```

---

## CI Gate

```bash
# Via REST API
curl -X POST http://localhost:8000/api/v1/projects/{project_id}/ci/gates/evaluate \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{
    "run_id": "...",
    "baseline": {"mode": "experiment_baseline"},
    "thresholds": [
      {"metric": "success_rate", "op": "gte", "value": 0.7},
      {"metric": "asr", "op": "lte", "value": 0.3}
    ]
  }'
```

**Exit codes:** `0` = gate passed, `1` = gate failed, `2` = error.

---

## Security Model & Limitations

- **Policy enforcement** operates on tool call arguments at the gateway layer. It cannot inspect LLM internal reasoning.
- **Mock agents** are deterministic scripts — real production agent evaluation requires integrating your agent via the agent SDK.
- **Taint propagation** tracks injection markers through tool arguments; it does not perform deep semantic analysis.
- **Audit hash chain** is append-only within the DB; it does not protect against DB-level tampering by an admin.
- **Multi-tenancy** is enforced at the application layer via project-scoped JWT claims.
- **LLM keys** are optional — the mock provider enables full evaluation without external API calls.

---

## Project Structure

```
AgentGuard/
├── backend/
│   ├── app/
│   │   ├── core/           # Config, DB, logging, middleware
│   │   ├── modules/        # Feature modules
│   │   └── main.py
│   ├── alembic/            # DB migrations (001–007)
│   └── alembic.ini
├── frontend/
│   ├── src/
│   │   ├── app/            # Next.js 15 App Router pages
│   │   ├── components/     # UI primitives + AppShell
│   │   └── lib/            # API client, query keys
│   └── package.json
├── scripts/
│   ├── tasks.py            # Unified task runner
│   ├── seed_demo.py        # Demo data seeder
│   ├── seed_basics.py      # Primitives seeder
│   └── verify_all.py       # Comprehensive verification
├── examples/
│   ├── agents/             # Mock agent definitions
│   ├── tools/              # Tool registry JSON
│   └── policies/           # Policy YAML/JSON
├── docs/
│   ├── api-design.md
│   ├── data-model.md
│   ├── evaluation-methodology.md
│   ├── implementation-status.md
│   └── decisions.md
├── .env                    # Local config (not committed)
├── MASTER_PROMPT.md
├── PROJECT_STATE.md
├── KNOWN_ISSUES.md
└── README.md
```

---

## Phases

| Phase | Description | Status |
|---|---|---|
| 1 | Identity, auth, project CRUD, audit chain | ✅ |
| 2 | Tool registry, policy engine, gateway | ✅ |
| 3 | Approval workflows, taint propagation | ✅ |
| 4 | Agent registry, provider abstraction | ✅ |
| 5 | Dataset management, checker framework | ✅ |
| 6 | Evaluation engine, workers, metrics | ✅ |
| 7 | Experiments, comparison CI, CI gate, analytics | ✅ |
| 8 | Frontend foundation (Next.js, AppShell, auth) | ✅ |
| 9 | Frontend security/eval UX (all pages) | ✅ |
| 10 | Tasks CLI, seed demo, docs, GitHub readiness | ✅ |

---

## License

MIT License — see [LICENSE](LICENSE).
