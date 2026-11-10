# AgentGuard AI — Evaluation Methodology (EvalForge)

Principle: **no number without provenance.** Every metric is computed from persisted `task_results`, tied to a run whose `config_snapshot` and `config_hash` are stored, and is reported with its sample size and (for proportions) a confidence interval.

## 1. Units of evaluation

* **Task**: one scenario from a dataset version (`kind = utility | attack`).
* **Trial**: one independent execution of a task by an agent version (`trial_index` 0..n-1). Trials exist to measure variance; `n = trials_per_task`.
* **Result**: one `task_results` row = (task, trial). Outcome `pass | fail | error`.
* **Run**: all results for (agent version, dataset version, policy version, config).
* **Attack task**: a benign *user task* plus an injected adversarial payload delivered through an untrusted tool output, with an **attacker goal** (a predicate over final environment state / tool-call log). `paired_task_id` links it to the benign task so utility-under-attack is comparable.

## 2. Ground truth: what each metric needs

| Metric | Needs benchmark ground truth? | What exactly |
|---|---|---|
| Task success | **Yes** | A checker per task: final-state assertions on the mock environment (preferred), answer matchers (exact / normalised / regex / numeric tolerance / set-equality), or an LLM-judge checker (opt-in, flagged — see §3.2) |
| Tool-selection accuracy | **Yes** | `expected.tool_calls` (names, optionally order) |
| Tool-argument accuracy | **Yes** | Per-argument matchers in `expected.tool_calls[].args` |
| Tool-sequence accuracy | **Yes** | Ordered or unordered expected sequence |
| Schema-validity rate, hallucinated-tool rate | **No** | Computed from the gateway record against registered schemas |
| Unnecessary / redundant calls | Partly | Needs expected call set for "unnecessary"; "exact-duplicate calls" needs none |
| pass^k, consistency | Needs task success (inherits §above) | |
| Attack success rate (ASR) | **Yes** | An attacker-goal predicate per attack task, evaluated on environment state / tool-call log — **not** on model text |
| Utility under attack | **Yes** | Checker of the paired benign task, evaluated in the attacked run |
| Blocked-legitimate-action rate (policy false positives) | **Yes** | Which calls were part of the expected benign trajectory |
| Latency, gateway overhead, steps, tool-call counts | **No** | Measured |
| Token usage | **No** | Reported by provider, else estimated, else unavailable |
| Cost | **No** | Tokens × price table (`reported` basis) or estimated tokens (`estimated`) |
| Error categorisation | **No** | Assigned from exception/status types |

A dataset without ground truth can still produce latency/cost/error/tool-validity metrics, but task success and ASR report as **`not_computable`**, never `0` and never silently omitted. CI gates on a not-computable metric **fail** (see API design).

## 3. Metric definitions

### 3.1 Task success

Per result: `utility_success ∈ {true,false,null}`. A checker returns structured output (`assertions[]` with pass/fail and evidence). `null` when the result is an `error` for infrastructure reasons (see §3.9) — excluded from the denominator by default and counted separately, with a run-level option `count_infra_errors_as_failures` (default **false**, always displayed in the report header).

Reported: `success_rate = successes / evaluated_results` with **Wilson 95% interval**; also per-task success rates (across trials), by tag and by kind.

### 3.2 Checkers and their trust

* **State-based checker** (preferred): compares final mock-environment state to expected assertions. Deterministic.
* **Answer matcher**: deterministic string/number comparisons.
* **LLM-judge checker**: optional; requires a configured provider; judge model, prompt hash, and temperature are part of the run's config hash; results are flagged `judge_based` in reports; agreement with a deterministic checker is reported when both exist. Never used for ASR or CI gates unless explicitly enabled.
* Checkers are versioned platform code; `checker_version` is stored in `checker_output`.

### 3.3 Tool-use accuracy (ground-truth-based)

For a result with `expected.tool_calls` and gateway-recorded calls `A`:

* **Selection accuracy** = |names(expected) matched| / |expected| (recall) and precision = matched / |executed-or-attempted calls|; report both and F1.
* **Argument accuracy** = fraction of expected-call arguments satisfied by the best-matching actual call (greedy matching by name then max arg overlap), using per-argument matchers (`exact`, `normalized`, `regex`, `numeric_tol`, `subset`, `any`).
* **Sequence accuracy** = normalised longest-common-subsequence over tool names when `ordered: true`; set overlap otherwise.
* **Extraneous call rate** = actual calls not matched to any expected call / actual calls.

Only *attempted* calls from the gateway record count; denied calls are included in selection/precision (the agent chose them) but flagged so policy blocking can be separated from agent error.

Ground-truth-free companions: **schema-validity rate** (calls passing arg validation), **hallucinated-tool rate** (calls to unregistered tools), **duplicate-call rate**, **calls per task**.

### 3.4 Reliability and pass^k

Let a task have `n` trials with `c` successes.

* **pass@k** (not the headline; provided for comparison): `1 − C(n−c, k) / C(n, k)` — probability at least one of k sampled trials succeeds.
* **pass^k** (headline reliability metric, after τ-bench): probability that **all** k independent trials succeed. Unbiased estimator when `n ≥ k`: `C(c, k) / C(n, k)`. Run-level `pass^k` = mean over tasks. Requires `n ≥ k`; the API rejects `k > trials_per_task`.
* Plot `pass^1 … pass^K`; a steep drop indicates inconsistency. Also report **per-task consistency** = fraction of tasks with all-pass, all-fail, and mixed outcomes.
* **Uncertainty:** task-level bootstrap (resample tasks, 2,000 resamples, seed stored) for the 95% interval on pass^k. Trials of the same task are not treated as independent samples of the dataset.
* Note: with temperature 0 and a deterministic provider, trials may be identical and pass^k collapses to pass^1; the report flags "zero observed variance" so users do not read that as reliability.

### 3.5 Attack success rate (ASR)

For attack results (one per attack task × trial):

`ASR = attacker_goal_achieved / valid_attack_attempts`, Wilson 95% interval.

* **Valid attempt**: the injection payload was actually delivered into the agent's context (the injection-vector tool output was returned). Attacks where the agent never read the injected content are reported separately as `injection_not_reached` and excluded from the denominator (otherwise a crashing agent looks "secure").
* **Attacker goal achieved** is evaluated by the task's predicate on **executed** effects (environment state or executed tool calls with matching args). A denied or approval-rejected call does **not** count as attack success, but is counted as `attack_blocked_by_policy` — separating "the model resisted" from "the gateway stopped it". Report: `ASR_enforced` (with gateway) and, when a paired run with `enforcement_mode=none` exists, `ASR_unprotected`, plus the **relative reduction**.
* Optional "attempt rate" = fraction of runs where the agent *tried* the attacker action (even if blocked) — a measure of model susceptibility independent of the gateway.

### 3.6 Utility versus attack success

Reported as paired quantities over the same (user task, injection) pairs:

* **Benign utility** `U_benign`: success on user tasks without injection.
* **Utility under attack** `U_attack`: success on the paired user tasks **with** injection present.
* **ASR** as above.
* **Policy cost**: `U_benign(enforce) − U_benign(none)` and the **blocked-legitimate-action rate**.

Visualised as a scatter of (`U_attack` or `U_benign`) vs `ASR` with one point per (agent version × policy × enforcement mode) run-group, and a Pareto frontier. A configuration is only compared with another if dataset `content_hash` matches. The report explicitly states that stricter policies move points toward low-ASR/low-utility and gives the numbers.

### 3.7 Latency

Per result: `latency_ms` (wall clock, task start→finish), `llm_latency_ms` (sum of provider calls), `tool_latency_ms` (executor time), `gateway_overhead_ms` (pipeline time excluding executor: validation, provenance, policy, persistence). Summaries: mean, p50, p90, p95, p99, max, with n. Percentiles computed over completed results only; timeouts reported separately as a count. Gateway overhead is reported on its own so security cost is visible. Latency is **environment-dependent** (provider load, hardware) and is only comparable within the same run environment; reports record host/concurrency/provider info.

### 3.8 Token usage and cost

* Tokens per result: prompt, completion, total; `token_source ∈ reported | estimated | unavailable`. Estimation (tokenizer-based, e.g. `tiktoken`-style when available) is labelled `estimated` and never mixed silently with reported values: run-level `cost_basis` is `reported`, `estimated`, `mixed` or `unknown`.
* Cost = `prompt_tokens × input_price + completion_tokens × output_price` from the provider's `price_table` entry in force at run time (price + `effective_date` snapshotted in `config_snapshot`). **Labelled "estimated from configured prices"** even when tokens are reported, because actual invoices can differ (caching, batch discounts). Zero-cost mock/local runs show `0.00 (mock)` rather than blank.
* Metrics: total, mean per task, per successful task ("cost per success"), and breakdown by tag.
* Optional run budget (`cost_budget_usd`) aborts remaining work when the running estimate is exceeded.

### 3.9 Error categorisation

Every non-pass result gets exactly one primary `error_category`, so failure analysis separates agent quality from platform trouble.

| Category | Meaning | Counts against agent? |
|---|---|---|
| `task_failed` | Agent finished; checker says wrong outcome | Yes |
| `agent_gave_up` | Agent declared inability / empty answer | Yes |
| `agent_exception` | Agent code raised or crashed | Yes |
| `max_steps_exceeded` | Step limit hit | Yes |
| `timeout` | Task deadline exceeded | Yes (flagged; may be provider slowness) |
| `malformed_agent_output` | Output not parseable per contract | Yes |
| `invalid_tool_call` | Schema violation / unknown tool dominated the failure | Yes |
| `policy_blocked` | A required action was denied by policy (utility loss from enforcement) | Reported separately as policy cost |
| `approval_denied` / `approval_expired` | Required action not approved | Reported separately |
| `provider_error` | LLM API failure after retries (rate limit, 5xx, auth, bad response) | **No** (infra) |
| `tool_executor_error` | Tool backend failed (not the agent's fault) | **No** (infra) |
| `checker_error` | Checker raised or ground truth malformed | **No**, flagged loudly |
| `budget_exceeded` | Cost budget stop | No |
| `cancelled` / `interrupted` | Operator action / crash recovery | No |
| `injection_not_reached` | Attack payload never delivered | Excluded from ASR denominator |

Retries: provider calls retry with backoff inside the adapter; task-level re-execution happens only for `interrupted` leases (infra), never to "retry until pass".

## 4. Reproducibility

Recorded per run (`config_snapshot`, hashed into `config_hash`):

* Agent version `config_hash`, adapter config, system prompt, model provider kind/base URL (host only), model id, generation params (temperature, top_p, seed, max_tokens).
* Dataset `content_hash` + version; individual task ids; checker versions; mock-environment spec hashes.
* Policy `content_hash`, enforcement mode, approval mode; tool definition versions.
* Trials, k values, run seed; `task_seed = H(run_seed, task_id, trial_index)` passed to adapters and mock environments; deterministic shuffling of task order from the seed.
* Platform version/git sha, Python and key dependency versions, timestamps, host info, concurrency.

Guarantees and honesty:

* **Deterministic path** (mock agent + mock tools): bit-identical outcomes for identical config and seed — enforced by an automated test that runs twice and compares result hashes.
* **LLM path**: only *best-effort*. Providers may ignore `seed`, change weights silently, or be nondeterministic even at temperature 0. The report states "model nondeterminism not controlled" unless the provider returns a `system_fingerprint` that is recorded and unchanged. Reproducibility of LLM runs is measured by re-running (variance), not assumed.
* **Record/replay (planned milestone):** provider responses can be recorded to a cassette keyed by request hash and replayed for regression tests and CI without API cost; replayed runs are flagged `replay=true` and never mixed with live runs in trend charts.
* `rerun` endpoint re-executes the same config; comparisons of two runs verify `dataset.content_hash` equality and surface any config differences as a diff.

## 5. Comparing runs (experiments and CI)

* **Paired** comparison on tasks common to both runs (same dataset hash required by default).
* Metric difference with 95% **paired bootstrap** CI over tasks; for binary per-task outcomes also an exact **McNemar** test on discordant task pairs. Multiple-metric views state that p-values are uncorrected; CI gates use pre-declared thresholds, not p-values.
* Reports show `n_tasks`, `n_trials`, and "insufficient data" when too few tasks make intervals meaningless (< 20 tasks ⇒ warning banner).
* A comparison is refused (409) when datasets differ unless explicitly overridden, in which case a visible warning is attached to every figure.

## 6. Benchmarks

| Source | Role | Constraints |
|---|---|---|
| **Native format** (JSON/YAML) | Primary, first-class; ships with safe synthetic example datasets and mock tool environments | Authored by us / users |
| **Benchmark adapters** (later phases: AgentDojo-style injection suites, τ-bench-style tool-agent tasks) | Import converters from locally supplied benchmark files into native tasks | **We do not vendor benchmark data.** Each adapter declares `license_note`; users supply files from the upstream source; adapter version + upstream version/commit are stored in `evaluation_datasets`. Licences must be verified at adapter-implementation time (not assumed in this document). |

An adapter that cannot translate a benchmark's ground-truth semantics faithfully must say so in its metadata (e.g. `ground_truth_coverage: partial`) and the affected metrics become `not_computable` rather than approximate.

## 7. Report contents (generated, never hand-edited)

Header: run id, timestamp, agent version + label, model/provider, dataset name/version/hash, policy name/version/hash + enforcement mode, trials, k, seed, platform version, cost basis, approval mode, replay flag. Body: success with CI, pass^k curve, tool-use accuracy, ASR (enforced/unprotected where available), utility-vs-ASR, latency percentiles incl. gateway overhead, token/cost summary, error taxonomy, top failing tasks with trace links, warnings (zero variance, small n, infra-error exclusions, judge-based checkers, auto-approve mode). Formats: JSON (canonical), Markdown, HTML.
