# Architecture Decisions

This file records non-obvious implementation decisions made during the build.

---

## ADR-001: SQLAlchemy Cython Extensions Disabled (Windows App Control)

**Date:** 2026-11-07  
**Status:** Active workaround

**Context:** Windows Application Control policy blocks unsigned Cython `.pyd` extension files in the SQLAlchemy installation inside `.venv`. This caused `ImportError: DLL load failed` on startup.

**Decision:** Rename all `*.pyd` files in `.venv/Lib/site-packages/sqlalchemy/` to `*.pyd.disabled`. SQLAlchemy falls back to its pure-Python implementations transparently.

**Command:**
```powershell
Get-ChildItem .\.venv\Lib\site-packages\sqlalchemy -Recurse -Filter "*.pyd" |
  ForEach-Object { Rename-Item $_.FullName "$($_.FullName).disabled" }
```

**Consequence:** Slight performance reduction for ORM operations (no Cython speedups). All functionality preserved.

---

## ADR-002: TaskResult Gets experiment_id and triggered_by Fields

**Date:** 2026-11-08  
**Status:** Active

**Context:** Phase 7 migration `007_phase7_experiments.py` added `experiment_id` and `triggered_by` columns to the `task_results` table. However, the ORM model `TaskResult` in `backend/app/modules/evaluations/models.py` only had these fields on `EvaluationRun`, not on `TaskResult`. This caused a 500 error on run creation when SQLAlchemy tried to insert task result rows.

**Decision:** Added `experiment_id` (FK to `experiments`) and `triggered_by` (string) columns to `TaskResult` ORM model.

**Files changed:** `backend/app/modules/evaluations/models.py` lines ~132-138.

---

## ADR-003: approval_mode Valid Values

**Date:** 2026-11-08  
**Status:** Active

**Context:** The gateway session `approval_mode` field accepts only: `"human"`, `"auto_deny"`, `"auto_approve_scripted"`. The value `"auto_approve"` is **not** valid and returns 422.

**Reason:** Auto-approval of arbitrary tool calls is a security risk; only scripted/deterministic rules may be auto-approved.

---

## ADR-004: Policy Publish Validation Requires All Referenced Tools Registered

**Date:** 2026-11-08  
**Status:** Active

**Context:** When publishing a policy, the backend validates that every `tool_name` referenced in policy conditions exists in the project's tool registry. Publishing fails with 422 if any referenced tool is missing.

**Decision:** The `seed_demo.py` and `seed_basics.py` scripts must register all tools (including `http_fetch`) **before** creating and publishing policies that reference those tools.

---

## ADR-005: Bootstrap CI Seeded from Run ID Hash

**Date:** 2026-11-09  
**Status:** Active

**Context:** The comparison engine runs 2000 bootstrap resamples to compute 95% CI for metric deltas. Results must be reproducible across API calls.

**Decision:** RNG seed = `int(hashlib.sha256((baseline_run_id + candidate_run_id).encode()).hexdigest()[:8], 16)`. Same run pair always produces the same CI bounds.

---

## ADR-006: Postgres Must Be Started with pg_ctl (Not postgres.exe Directly)

**Date:** 2026-11-10  
**Status:** Active

**Context:** Starting `postgres.exe` directly (as a daemon) leaves the postmaster in a state where it listens on port 5432 but hangs before completing crash recovery (WAL replay). Clients that connect receive a TCP handshake but then hang waiting for the protocol response.

**Decision:** Always use `pg_ctl start -D ./pgdata -w -t 60` which waits until the server reports "database system is ready to accept connections" before returning.

**Symptom of wrong startup:** asyncpg `connect()` times out even though `netstat` shows port 5432 as `LISTENING`.

---

## ADR-007: McNemar Test on Per-Task Binary Outcomes

**Date:** 2026-11-09  
**Status:** Active

**Context:** The comparison endpoint runs both bootstrap CI and exact McNemar test for binary metrics (success, ASR).

**Decision:** Per-task binary outcome = `success_fraction >= 0.5` (i.e., majority of trials for that task succeeded). This threshold is documented in the API response `mcnemar_note` field. McNemar uses exact two-sided binomial on the discordant cell count.

---

## ADR-008: Metric Unavailability Fails CI Gate Checks

**Date:** 2026-11-09  
**Status:** Active

**Context:** A metric that cannot be computed (e.g., ASR when no attack tasks exist) returns `{"available": false, "reason": "..."}` from `resolve_metric()`.

**Decision:** A CI gate threshold check against an unavailable metric **fails** with `reason: "metric_unavailable"` rather than being skipped. This is conservative: if you configured a gate on a metric and it can't be computed, the gate fails to alert you.

---

## ADR-009: Frontend Types Generated from openapi.json

**Date:** 2026-11-09  
**Status:** Active

**Context:** Frontend TypeScript types must exactly match backend schemas.

**Decision:** Types are generated via `npx openapi-typescript openapi.json -o frontend/src/lib/api/schema.d.ts`. The generated file is excluded from git (`.gitignore`). Run `python scripts/tasks.py gen-api` to regenerate after backend changes.

---

## ADR-010: Idempotency Key for CI Gate (24-hour window)

**Date:** 2026-11-09  
**Status:** Active

**Context:** CI pipelines may retry on transient failures, re-submitting the same gate evaluation request.

**Decision:** `POST /ci/gates/evaluate` accepts `Idempotency-Key` header. Same key + same body returns the stored result (200). Same key + different body returns 409. Keys expire after 24 hours.
