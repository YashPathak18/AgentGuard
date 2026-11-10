# AgentGuard AI — Implementation Roadmap

Each phase is independently testable, ends with a green test suite, updated docs and `PROJECT_STATE.md`, and does **not** start automatically. Backend-first so the frontend is built against a real, tested API. Docker appears only in Phase 16.

## 1. Phases

| Phase | Name | Delivers | Exit criteria (all must be demonstrated by real test output) |
|---|---|---|---|
| **1** | Foundation | Repo scaffold, `pyproject.toml`, ruff/mypy/pytest/import-linter config, `Settings`, structlog + redaction, DB engine, Alembic baseline, app factory, health endpoints, RFC 7807 errors, pagination helpers, Makefile, `.env.example`, GitHub CI (lint/type/test), `docs/decisions.md`, `docs/implementation-status.md` | `pytest` green against local Postgres; `alembic upgrade/downgrade/upgrade` works; `/health/ready` reflects DB state; redaction unit tests; import-linter passes |
| **2** | Identity, projects, RBAC | users, projects, project_members, api_keys; Argon2id; JWT access/refresh cookie; role dependencies; route-auth coverage test | Auth flows, token revocation, cross-tenant 404 tests, API-key scope tests, login throttling test |
| **3** | Audit foundation | `audit_events` + hash chain + immutability trigger + `AuditWriter`; verify endpoint; wired into Phase 2 mutations | Tamper test (manual UPDATE rejected; forged row detected by verify); concurrent-insert chain test |
| **4** | Providers, agents, versions, adapter contract | model_providers, agents, agent_versions (+hash/immutability), `LLMProvider` + mock + OpenAI-compatible (httpx, retries, timeouts, error mapping), `AgentAdapter` contract, mock adapter | Provider tested against a local fake HTTP server (429/5xx/timeout/malformed JSON); version dedupe; hash stability tests; no keys in logs test |
| **5** | Tracing | Span recorder, OTel-shaped model, optional OTLP exporter, `execution_traces` persistence with caps/redaction | Span tree tests; truncation flag test; trace-id propagation |
| **6** | Tool registry + mock environments + executors | `tool_definitions`, JSON-Schema validation, mock executor, example mock environments (inbox, files, CRM) with deterministic state | Schema registration rules (reject `additionalProperties` open schemas); env determinism test |
| **7** | Datasets, tasks, checkers | evaluation_datasets/tasks, native importer, publish/immutability, checker framework (state, matcher), path-confined import | Import validation tests; hash stability; checker unit tests incl. malformed ground truth → `checker_error` |
| **8** | EvalForge runner | evaluation_runs, task_results queue (`SKIP LOCKED`), worker loop, timeouts, cancel/resume, crash-recovery, error categorisation, run snapshot/hash; evals call tools **through gateway client stub** (in-process, pass-through policy) | Deterministic double-run identical-hash test; concurrency test; kill-and-resume test; budget stop test |
| **9** | Metrics & reports | success w/ Wilson CI, tool-use accuracy, pass^k (+bootstrap), latency, tokens/cost basis, JSON/MD/HTML report | Metrics verified against hand-computed fixtures and known closed-form cases (e.g. pass^k estimator properties); report includes full provenance header |
| **10** | Experiments & comparison | experiments, paired bootstrap, McNemar, dataset-hash guard | Statistical routines tested vs fixtures; mismatch guard tests |
| **11** | OpenAI-compatible & custom-Python adapters | `openai_compat` tool loop, `python_callable` subprocess host + `agentguard-sdk` client, env stripping, rlimits | Tests with scripted fake chat-completions server; subprocess crash/timeout tests; host cannot read platform env |
| **12** | Gateway core | `gateway_sessions`, session tokens, pipeline steps 1–5 & 8–12 (validation, limits, execute, persist), `tool_calls`, `security_events`, gateway HTTP API + in-process client; eval runner switched to real gateway | Unregistered-tool deny; schema-violation deny; limit race test (concurrent calls); recorded truth equals executed calls |
| **13** | Provenance & policy engine | provenance records/fingerprints/value matcher, taint; policy tables, DSL, evaluator, versioning/publish, simulate endpoint; fail-closed handling | Property tests (deny-overrides, default-deny, determinism); matcher tests incl. documented *misses* (paraphrase) asserted as known limitations; policy-exception ⇒ deny test |
| **14** | Approvals & attack evaluation | approval_requests flow (hash-bound, TTL, self-approval rule), run `approval_mode`s; attack tasks, ASR/utility-vs-ASR, unprotected-vs-enforced pairing, injection mock agent (vulnerable and resistant variants) | TOCTOU test (changed args ⇒ rejected); expiry test; ASR computed on a seeded vulnerable agent: high unprotected, reduced enforced — **measured, not asserted** |
| **15** | CI gates & CLI | `ci_gate_results`, `/ci/gates/evaluate`, `agentguard-ci` CLI, GitHub Actions workflow, example repo usage | Gate pass/fail/metric_unavailable tests; idempotency tests; workflow exercised on the repo itself with mock agent |
| **16** | Frontend foundation | Next.js scaffold, shadcn, generated OpenAPI types, auth (memory token + refresh), app shell, projects, agents, datasets pages | Type-check/lint/build green; Vitest for client & hooks; contract-drift CI check; Playwright login smoke |
| **17** | Frontend: evaluation UX | Runs list/wizard/detail, trace viewer, metrics charts (pass^k, latency, cost, taxonomy), experiments comparison | Component tests; Playwright flow: create run with mock agent → view results |
| **18** | Frontend: security UX | Tool registry, policy editor + simulator, sessions timeline, security events, approvals queue, audit view, CI page, utility-vs-ASR chart | Playwright: approve/deny flow end-to-end; policy simulate parity with backend |
| **19** | Hardening & examples | Example agents/datasets/policies, seed command (real mock runs), security checklist pass (SSRF, path traversal, secrets scan), dependency audit, performance sanity, docs consolidation | Documented clean-machine walkthrough; secret-scan clean; load smoke test numbers recorded |
| **20** | Docker (optional) & packaging | Dockerfiles, compose, ZIP packaging script, **clean-directory extraction and setup verification** | ZIP extracted to a temp dir; documented steps followed verbatim; tests pass there |

Parallelisable if desired: Phase 4/5/6 are loosely coupled; frontend phases could start after Phase 10 for evaluation UX, but sequential is the default to keep each session small.

## 2. Cross-phase definition of done

* Code + tests + migration + docs (README, architecture, implementation-status, decisions, PROJECT_STATE).
* `ruff`, `mypy --strict` on core modules, `pytest` with coverage reporting, `import-linter` green.
* No stub endpoint returning canned success; unimplemented features absent rather than faked.
* Reported test results are copied from actual command output.
* New external calls have timeout + retry + malformed-response tests.

## 3. Test strategy

| Layer | Approach |
|---|---|
| Unit | Pure domain: policy evaluator, provenance matcher, metrics, hashing, redaction, checkers (pytest + Hypothesis property tests for policy/metrics) |
| Integration | FastAPI + real PostgreSQL (separate test DB, transaction-per-test or truncate), httpx `AsyncClient` |
| Contract | OpenAPI snapshot; frontend generated types freshness check |
| End-to-end | Mock agent + mock tools + gateway + run + metrics, entirely local and deterministic; later Playwright for UI |
| Security | Negative tests per endpoint (authz, tenancy), SSRF/path-traversal fixtures, fail-closed tests, secret-in-log scanning |
| Determinism | Double-run equality on deterministic path |

## 4. Technical risks and mitigations

| # | Risk | Impact | Mitigation |
|---|---|---|---|
| R1 | **Benchmark licensing/redistribution** — upstream benchmark licences/terms may restrict redistribution or commercial use; some include harmful-payload text | Legal exposure; ZIP deliverable could violate terms | Never vendor benchmark data; adapters import from user-supplied paths; store upstream source/version/licence note; ship only our own synthetic, safe example datasets; verify each licence at adapter time and record it in `docs/decisions.md` |
| R2 | **External API cost and rate limits** | Runaway spend; flaky CI | Mock provider default; opt-in live providers; per-run `cost_budget_usd`; concurrency caps and provider rate limiter; record/replay cassettes; CI uses mock/replay only unless a secret is configured |
| R3 | **Agent compatibility** — real agents use frameworks, streaming, multi-agent graphs, bespoke tool formats | Adapter contract too narrow | Contract is deliberately minimal (`run(task, env)`); gateway client is the only required integration point; `http_agent` adapter planned; compatibility limits documented; no LangChain/LangGraph dependency |
| R4 | **Provenance limitations** — value matching misses paraphrase/derived content; session taint is coarse; cooperative refs forgeable | Overstated security claims; false negatives and false positives | Documented limits (security-model §6.3); policies key on taint for high-risk sinks; tests assert known misses; reports phrase ASR as scenario-specific; utility-vs-ASR measurement quantifies cost of coarse controls |
| R5 | **Evaluation reproducibility** — provider nondeterminism, silent model updates, seed ignored, clock/network variance | Non-comparable results | Snapshot + hash everything; deterministic path guarantees; LLM variance measured via trials; fingerprint capture; replay mode; comparisons guarded by dataset hash; explicit warnings |
| R6 | **Evaluator validity** — weak checkers, LLM-judge bias, ground-truth errors | Misleading success/ASR numbers | State-based checkers preferred; judge-based flagged and excluded from gates by default; `checker_error` surfaced separately; fixtures with known answers |
| R7 | **Custom Python agent execution** = arbitrary code on the platform host | Host compromise | Subprocess with stripped env and rlimits; explicit "not a sandbox" docs; recommend running the worker in a disposable container/VM; no remote code upload in default config (entrypoint must exist locally) |
| R8 | **Gateway bypass** in live deployments | Security theatre | Documented deployment requirement; evals unaffected; future: egress-restricted deployment guide |
| R9 | **Postgres-as-queue** limits | Throughput ceiling | Adequate (LLM latency dominates); lease/heartbeat design; documented migration path if needed |
| R10 | **Audit immutability** relies on DB permissions | Superuser tampering | Hash chain + restricted role; documented head-hash export hardening step |
| R11 | **ReDoS / expensive policy matching** | DoS via policy rules or args | Restricted regex/glob subset, length caps, linear-time engine if available, per-evaluation budget |
| R12 | **Scope size** — 20 phases is large for a solo build | Burnout/incompletion | Strict phase gating; each phase independently valuable; Phases 1–11 already yield a working eval platform; security core (12–14) is the differentiator; frontend phases can be trimmed (e.g. defer audit/CI pages) without breaking backend |
| R13 | **Local-dev friction**: tests need a local PostgreSQL 16+ (no Docker initially) | Setup failures | `Makefile` targets (`make db-create`), documented install per OS, `AGENTGUARD_TEST_DATABASE_URL`; fail fast with a clear message if the DB is unreachable |
| R14 | **Frontend/back contract drift** | Broken UI | Generated types; CI staleness check |

## 5. Assumptions to confirm before Phase 1

1. PostgreSQL 16+ is installed locally (or you accept the `make db-create` helper), and Python 3.12+ and Node 20+ are available.
2. Package tooling: **`uv`** for Python (fast, lockfile) and **pnpm** for the frontend. If you prefer pip/npm, say so now.
3. Default `AGENTGUARD_OWNERS_CAN_APPROVE=true` for single-developer use; separation of duties available by config.
4. First benchmark adapter to implement after native format: an AgentDojo-style injection suite (licence verified at that time).
5. Phase 8 intentionally uses an in-process gateway stub, replaced by the real gateway in Phase 12 — the contract (`ToolGatewayClient`) is fixed in Phase 4 so nothing in agents/adapters changes.
