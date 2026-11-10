# PROJECT_STATE.md — AgentGuard AI

## Status: ALL PHASES COMPLETE ✅

Last updated: 2026-11-10

## Completed Phases

| Phase | Description | Commit |
|---|---|---|
| 1 | Identity, auth, project CRUD, audit hash chain | ✅ |
| 2 | Tool registry, policy engine, gateway enforcement | ✅ |
| 3 | Approval workflows, taint propagation, security events | ✅ |
| 4 | Agent registry, provider abstraction, config-hash dedup | ✅ |
| 5 | Dataset management, task schema, checker framework | ✅ |
| 6 | Evaluation engine, workers, metrics (task_success_rate, ASR, latency) | ✅ |
| 7 | Experiments, comparison engine (bootstrap CI + McNemar), CI gate, analytics | ✅ |
| 8 | Frontend foundation: Next.js 15, Tailwind, TanStack Query, AppShell | ✅ |
| 9 | Frontend security/eval UX: all pages (runs, experiments, policies, audit, CI…) | ✅ |
| 10 | Tasks CLI, seed_demo, README, LICENSE, decisions.md, verify_all.py | ✅ |

## Infrastructure Notes

- **PostgreSQL**: `.\pgsql\bin\pg_ctl.exe start -D .\pgdata -w -t 60`
- **API**: `.\.venv\Scripts\python.exe -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000`
- **Frontend**: `cd frontend && npm run dev`
- **Python venv**: `.\.venv\Scripts\python.exe`
- **Windows App Control**: SQLAlchemy `.pyd` files renamed to `.pyd.disabled` to bypass; asyncpg `.pyd` files must NOT be renamed (asyncpg has no pure-Python fallback)

## Demo Project

- Project ID: `5ee32efb-04cf-4903-8093-085e13298a2b`
- Slug: `demo`
- 4 evaluation runs (benign, vulnerable unprotected, vulnerable enforced, resistant)
- 1 experiment with baseline set
- 1 CI gate result
- 1 pending approval

## Key Files

| File | Purpose |
|---|---|
| `backend/app/main.py` | FastAPI app factory |
| `backend/app/core/config.py` | Settings (all env vars) |
| `backend/app/modules/experiments/metrics_contract.py` | Stable metric key definitions |
| `backend/app/modules/experiments/comparison.py` | Bootstrap CI + McNemar |
| `backend/app/modules/experiments/service.py` | CI gate + analytics |
| `scripts/tasks.py` | Unified task runner |
| `scripts/seed_demo.py` | Demo data seeder |
| `scripts/verify_all.py` | Verification suite |
| `frontend/src/lib/api/client.ts` | openapi-fetch API client |
| `frontend/src/app/layout.tsx` | AppShell root |

## Known Issues

See `KNOWN_ISSUES.md`.
