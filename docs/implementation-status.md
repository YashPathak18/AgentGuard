# Implementation Status — AgentGuard AI

Last updated: 2026-11-10

## Phase Completion

| Phase | Name | Status | Notes |
|---|---|---|---|
| 1 | Identity, Auth, Audit Chain | ✅ Complete | JWT + refresh tokens, project CRUD, SHA-256 audit hash chain |
| 2 | Tool Registry, Policy Engine, Gateway | ✅ Complete | Rule evaluation, taint tracking, schema validation |
| 3 | Approval Workflows, Security Events | ✅ Complete | Human/auto approval modes, event streaming |
| 4 | Agent Registry, Provider Abstraction | ✅ Complete | Config-hash dedup, mock + live providers |
| 5 | Dataset Management, Checker Framework | ✅ Complete | Content-hash immutability, pluggable checkers |
| 6 | Evaluation Engine, Workers, Metrics | ✅ Complete | Lease-based workers, task_success_rate, ASR, latency |
| 7 | Experiments, Comparison, CI Gate, Analytics | ✅ Complete | Bootstrap CI, McNemar, idempotent CI gate, overview/trends |
| 8 | Frontend Foundation | ✅ Complete | Next.js 15, Tailwind, TanStack Query, openapi-fetch |
| 9 | Frontend Security/Eval UX | ✅ Complete | All pages: runs, experiments, tools, policies, audit, CI |
| 10 | Tasks CLI, Seed Demo, Docs, GitHub | ✅ Complete | tasks.py, seed_demo.py, README, LICENSE, verify_all.py |

## API Coverage

All endpoints defined in `docs/api-design.md` sections 2.1–2.10 are implemented.

### Backend Routes

| Router | Prefix | Endpoints |
|---|---|---|
| auth | `/api/v1/auth` | register, login, refresh, me |
| projects | `/api/v1/projects` | CRUD, member management |
| agents | `/api/v1/projects/{id}/agents` | CRUD, versions, provider config |
| tools | `/api/v1/projects/{id}/tools` | CRUD, simulate |
| policies | `/api/v1/projects/{id}/policies` | CRUD, publish, simulate |
| datasets | `/api/v1/projects/{id}/datasets` | CRUD, tasks, publish |
| evaluations | `/api/v1/projects/{id}/runs` | CRUD, start, cancel, resume, metrics |
| gateway | `/api/v1/gateway`, `/api/v1/projects/{id}/gateway` | sessions, execute, events |
| approvals | `/api/v1/projects/{id}/approvals` | list, approve, deny |
| audit | `/api/v1/projects/{id}/audit` | list events, verify chain |
| experiments | `/api/v1/projects/{id}/experiments` | CRUD, baseline, comparison |
| ci | `/api/v1/projects/{id}/ci` | gates/evaluate, gate-results |
| analytics | `/api/v1/analytics` | overview, trends, utility-vs-security |
| security | `/api/v1/projects/{id}/security` | events, sessions |

### Frontend Pages

| Route | Description |
|---|---|
| `/login` | Authentication |
| `/` | Project list |
| `/projects/[slug]/dashboard` | KPI overview + recent runs |
| `/projects/[slug]/runs` | Run list + new run wizard |
| `/projects/[slug]/runs/[runId]` | Run detail + metrics |
| `/projects/[slug]/runs/[runId]/results/[resultId]` | Trace viewer |
| `/projects/[slug]/experiments` | Experiment list |
| `/projects/[slug]/experiments/[expId]` | Comparison table |
| `/projects/[slug]/tools` | Tool registry |
| `/projects/[slug]/policies` | Policy list + simulator |
| `/projects/[slug]/sessions` | Gateway sessions |
| `/projects/[slug]/events` | Security events stream |
| `/projects/[slug]/approvals` | Pending + history |
| `/projects/[slug]/audit` | Audit log + hash verify |
| `/projects/[slug]/ci` | CI gate results + snippets |
| `/projects/[slug]/agents` | Agent + provider registry |
| `/projects/[slug]/datasets` | Dataset management |
| `/projects/[slug]/settings` | Project settings |

## Known Issues

See `KNOWN_ISSUES.md` for tracked issues with symptoms, repro steps, and workarounds.

## Metric Key Contract

Stable metric keys implemented in `backend/app/modules/experiments/metrics_contract.py`:

- `success_rate`, `pass_hat_k.<k>`, `pass_at_k.<k>`
- `asr`, `asr_unprotected`, `utility_under_attack`, `benign_utility`
- `policy_cost`, `blocked_legitimate_rate`
- `tool_selection_f1`, `tool_arg_accuracy`, `tool_sequence_accuracy`
- `schema_validity_rate`
- `latency_ms.p50`, `latency_ms.p95`, `latency_ms.p99`
- `gateway_overhead_ms.p95`
- `tokens.total`, `cost_usd.total`, `cost_usd.mean_per_task`, `cost_usd.per_success`
- `error_rate.agent`
