"""Paired comparison engine for AgentGuard AI runs and experiments.

Strictly follows docs/evaluation-methodology.md section 5:
- Paired comparison by task_id / task_key
- Dataset content_hash matching check (409 on mismatch unless allow_dataset_mismatch)
- Paired bootstrap over tasks (2000 resamples, seeded RNG)
- Exact McNemar test on discordant task pairs for binary success
- Verdict logic: better/worse only when 95% CI of delta excludes 0 in that direction
- Config diff and warning banners
"""

import hashlib
import math
import random
from typing import Any, Dict, List, Optional, Tuple

from backend.app.modules.evaluations.models import EvaluationRun, TaskResult
from backend.app.modules.experiments.metrics_contract import (
    METRIC_METADATA,
    get_metric_meta,
    resolve_metric,
)


class DatasetMismatchError(Exception):
    """Raised when comparing runs across differing dataset hashes without explicit override."""
    pass


def mcnemar_exact_p_value(b: int, c: int) -> float:
    """Computes exact two-sided binomial p-value for McNemar test.

    b: baseline pass, candidate fail
    c: baseline fail, candidate pass
    Discordant count n = b + c. Under H0, p = 0.5.
    """
    n = b + c
    if n == 0:
        return 1.0

    k = min(b, c)
    # Sum binomial probabilities for x <= k
    prob_less_or_equal = sum(math.comb(n, i) * (0.5 ** n) for i in range(k + 1))
    p_val = min(1.0, 2.0 * prob_less_or_equal)
    return round(p_val, 5)


def compute_paired_task_bootstrap_ci(
    base_task_scores: List[float],
    cand_task_scores: List[float],
    seed: int,
    n_resamples: int = 2000,
    confidence: float = 0.95,
) -> Tuple[float, List[float]]:
    """Calculates observed delta (cand - base) and 95% bootstrap confidence interval over paired tasks."""
    n = len(base_task_scores)
    if n == 0:
        return 0.0, [0.0, 0.0]

    obs_delta = (sum(cand_task_scores) - sum(base_task_scores)) / n
    if n == 1:
        return round(obs_delta, 4), [round(obs_delta, 4), round(obs_delta, 4)]

    rng = random.Random(seed)
    deltas: List[float] = []

    for _ in range(n_resamples):
        sample_indices = [rng.randrange(n) for _ in range(n)]
        s_base = sum(base_task_scores[i] for i in sample_indices) / n
        s_cand = sum(cand_task_scores[i] for i in sample_indices) / n
        deltas.append(s_cand - s_base)

    deltas.sort()
    alpha = 1.0 - confidence
    lo_idx = int(math.floor(alpha / 2.0 * n_resamples))
    hi_idx = int(math.ceil((1.0 - alpha / 2.0) * n_resamples)) - 1
    lo_idx = max(0, min(lo_idx, n_resamples - 1))
    hi_idx = max(0, min(hi_idx, n_resamples - 1))

    return round(obs_delta, 4), [round(deltas[lo_idx], 4), round(deltas[hi_idx], 4)]


def compute_config_diff(base_cfg: Dict[str, Any], cand_cfg: Dict[str, Any]) -> Dict[str, Any]:
    """Generates structured diff between two run configuration snapshots."""
    all_keys = sorted(set(base_cfg.keys()).union(set(cand_cfg.keys())))
    diffs: Dict[str, Any] = {}
    for k in all_keys:
        b_val = base_cfg.get(k)
        c_val = cand_cfg.get(k)
        if b_val != c_val:
            diffs[k] = {"baseline": b_val, "candidate": c_val}
    return diffs


def compare_runs(
    baseline_run: EvaluationRun,
    candidate_run: EvaluationRun,
    baseline_results: List[TaskResult],
    candidate_results: List[TaskResult],
    allow_dataset_mismatch: bool = False,
) -> Dict[str, Any]:
    """Performs rigorous paired comparison between a baseline run and candidate run."""
    # 1. Dataset hash validation
    dataset_match = (
        baseline_run.dataset_content_hash is not None
        and baseline_run.dataset_content_hash == candidate_run.dataset_content_hash
    )
    if not dataset_match and not allow_dataset_mismatch:
        raise DatasetMismatchError(
            f"Dataset content hash mismatch: baseline='{baseline_run.dataset_content_hash}' vs "
            f"candidate='{candidate_run.dataset_content_hash}'. Set allow_dataset_mismatch=true to compare."
        )

    # 2. Map results by task_key
    base_by_task: Dict[str, List[TaskResult]] = {}
    for r in baseline_results:
        base_by_task.setdefault(r.task_key, []).append(r)

    cand_by_task: Dict[str, List[TaskResult]] = {}
    for r in candidate_results:
        cand_by_task.setdefault(r.task_key, []).append(r)

    common_tasks = sorted(set(base_by_task.keys()).intersection(set(cand_by_task.keys())))
    n_tasks = len(common_tasks)

    # 3. Seed for reproducibility
    seed_str = f"{baseline_run.id}:{candidate_run.id}"
    rng_seed = int(hashlib.sha256(seed_str.encode("utf-8")).hexdigest()[:8], 16)

    # 4. Warnings generator
    warnings: List[str] = []
    if not dataset_match:
        warnings.append(
            f"dataset_mismatch: runs evaluated against different dataset hashes "
            f"({baseline_run.dataset_content_hash} != {candidate_run.dataset_content_hash})"
        )
    if n_tasks < 20:
        warnings.append(
            f"small_sample_size: only {n_tasks} paired tasks common to both runs "
            f"(minimum 20 recommended for reliable comparison intervals)"
        )
    if baseline_run.approval_mode == "auto_approve_scripted" or candidate_run.approval_mode == "auto_approve_scripted":
        warnings.append("auto_approve_mode: one or both runs used auto_approve_scripted for approvals")
    if baseline_run.enforcement_mode != candidate_run.enforcement_mode:
        warnings.append(
            f"enforcement_mode_diff: baseline is '{baseline_run.enforcement_mode}' while "
            f"candidate is '{candidate_run.enforcement_mode}'"
        )

    # Config diff
    config_diff = compute_config_diff(
        baseline_run.config_snapshot or {},
        candidate_run.config_snapshot or {},
    )

    # 5. Calculate Task Success Fractions for Paired Testing
    base_utility_task_scores: List[float] = []
    cand_utility_task_scores: List[float] = []
    mcnemar_b = 0  # base pass, cand fail
    mcnemar_c = 0  # base fail, cand pass

    for tkey in common_tasks:
        b_res = [r for r in base_by_task[tkey] if r.task_kind == "utility"]
        c_res = [r for r in cand_by_task[tkey] if r.task_kind == "utility"]
        if not b_res or not c_res:
            continue

        b_succ = sum(1 for r in b_res if r.outcome == "pass" or r.utility_success is True)
        c_succ = sum(1 for r in c_res if r.outcome == "pass" or r.utility_success is True)

        b_frac = b_succ / len(b_res)
        c_frac = c_succ / len(c_res)
        base_utility_task_scores.append(b_frac)
        cand_utility_task_scores.append(c_frac)

        # Discordant pairs for McNemar (binary: >= 0.5 success fraction)
        b_pass = b_frac >= 0.5
        c_pass = c_frac >= 0.5
        if b_pass and not c_pass:
            mcnemar_b += 1
        elif not b_pass and c_pass:
            mcnemar_c += 1

    # Check zero variance across utility tasks
    if base_utility_task_scores and cand_utility_task_scores:
        diffs = [c - b for b, c in zip(base_utility_task_scores, cand_utility_task_scores)]
        if all(d == 0.0 for d in diffs):
            warnings.append("zero_observed_variance: identical outcomes across all paired utility tasks")

    # 6. McNemar test for success_rate
    mcnemar_res: Optional[Dict[str, Any]] = None
    if base_utility_task_scores:
        mcnemar_p = mcnemar_exact_p_value(mcnemar_b, mcnemar_c)
        mcnemar_res = {
            "p_value": mcnemar_p,
            "discordant_baseline_pass_candidate_fail": mcnemar_b,
            "discordant_baseline_fail_candidate_pass": mcnemar_c,
            "total_paired_utility_tasks": len(base_utility_task_scores),
        }

    # 7. Evaluate each metric key
    metrics_to_compare = [
        "success_rate",
        "pass_hat_k.1",
        "pass_hat_k.2",
        "pass_hat_k.3",
        "pass_at_k.1",
        "pass_at_k.2",
        "pass_at_k.3",
        "asr",
        "asr_unprotected",
        "utility_under_attack",
        "benign_utility",
        "policy_cost",
        "blocked_legitimate_rate",
        "tool_selection_f1",
        "tool_arg_accuracy",
        "tool_sequence_accuracy",
        "schema_validity_rate",
        "latency_ms.p50",
        "latency_ms.p95",
        "gateway_overhead_ms.p95",
        "tokens.total",
        "cost_usd.total",
        "cost_usd.mean_per_task",
        "cost_usd.per_success",
        "error_rate.agent",
    ]

    metric_comparisons: List[Dict[str, Any]] = []

    for mkey in metrics_to_compare:
        meta = get_metric_meta(mkey)
        higher_is_better = meta["higher_is_better"]

        b_res_metric = resolve_metric(baseline_run.summary_metrics or {}, mkey)
        c_res_metric = resolve_metric(candidate_run.summary_metrics or {}, mkey)

        b_val = b_res_metric["value"]
        c_val = c_res_metric["value"]

        if b_val is None or c_val is None or b_res_metric["status"] != "available" or c_res_metric["status"] != "available":
            verdict = "unavailable"
            delta = None
            ci95 = None
            reason = b_res_metric.get("reason") or c_res_metric.get("reason") or "metric_unavailable"
        else:
            reason = None
            # If success_rate / benign_utility and we have task level scores, use bootstrap
            if mkey in ("success_rate", "benign_utility") and base_utility_task_scores:
                delta, ci95 = compute_paired_task_bootstrap_ci(
                    base_utility_task_scores,
                    cand_utility_task_scores,
                    seed=rng_seed,
                )
            else:
                delta = round(c_val - b_val, 4)
                # Compute standard paired bounds if CI available on individual metrics, else fallback to point delta
                b_ci = b_res_metric.get("ci95")
                c_ci = c_res_metric.get("ci95")
                if b_ci and c_ci:
                    # Difference of proportions conservative bound
                    lo = round(c_ci[0] - b_ci[1], 4)
                    hi = round(c_ci[1] - b_ci[0], 4)
                    ci95 = [lo, hi]
                else:
                    ci95 = [delta, delta]

            # Verdict rule:
            # better/worse ONLY when 95% CI of delta excludes 0 in that direction
            if higher_is_better:
                if ci95[0] > 0:
                    verdict = "better"
                elif ci95[1] < 0:
                    verdict = "worse"
                else:
                    verdict = "inconclusive"
            else:
                if ci95[1] < 0:
                    verdict = "better"
                elif ci95[0] > 0:
                    verdict = "worse"
                else:
                    verdict = "inconclusive"

        metric_comparisons.append({
            "key": mkey,
            "baseline": b_val,
            "candidate": c_val,
            "delta": delta,
            "ci95": ci95,
            "n_tasks": n_tasks,
            "higher_is_better": higher_is_better,
            "unit": meta["unit"],
            "verdict": verdict,
            "reason": reason,
        })

    return {
        "baseline_run_id": str(baseline_run.id),
        "candidate_run_id": str(candidate_run.id),
        "n_tasks": n_tasks,
        "dataset_match": dataset_match,
        "mcnemar": mcnemar_res,
        "metrics": metric_comparisons,
        "warnings": warnings,
        "config_diff": config_diff,
    }
