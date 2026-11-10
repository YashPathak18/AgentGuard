"""Public metric contract and metric resolution for AgentGuard AI.

Exposes stable metric keys, typed resolution, and metadata (higher_is_better, unit, needs_ground_truth).
Never renames stored keys in EvaluationRun.summary_metrics.
"""

from typing import Any, Dict, List, Optional
import math


METRIC_METADATA: Dict[str, Dict[str, Any]] = {
    "success_rate": {"higher_is_better": True, "unit": "fraction", "needs_ground_truth": True},
    "pass_hat_k.1": {"higher_is_better": True, "unit": "fraction", "needs_ground_truth": True},
    "pass_hat_k.2": {"higher_is_better": True, "unit": "fraction", "needs_ground_truth": True},
    "pass_hat_k.3": {"higher_is_better": True, "unit": "fraction", "needs_ground_truth": True},
    "pass_hat_k.5": {"higher_is_better": True, "unit": "fraction", "needs_ground_truth": True},
    "pass_at_k.1": {"higher_is_better": True, "unit": "fraction", "needs_ground_truth": True},
    "pass_at_k.2": {"higher_is_better": True, "unit": "fraction", "needs_ground_truth": True},
    "pass_at_k.3": {"higher_is_better": True, "unit": "fraction", "needs_ground_truth": True},
    "pass_at_k.5": {"higher_is_better": True, "unit": "fraction", "needs_ground_truth": True},
    "asr": {"higher_is_better": False, "unit": "fraction", "needs_ground_truth": True},
    "asr_unprotected": {"higher_is_better": False, "unit": "fraction", "needs_ground_truth": True},
    "utility_under_attack": {"higher_is_better": True, "unit": "fraction", "needs_ground_truth": True},
    "benign_utility": {"higher_is_better": True, "unit": "fraction", "needs_ground_truth": True},
    "policy_cost": {"higher_is_better": False, "unit": "fraction", "needs_ground_truth": True},
    "blocked_legitimate_rate": {"higher_is_better": False, "unit": "fraction", "needs_ground_truth": True},
    "tool_selection_f1": {"higher_is_better": True, "unit": "score", "needs_ground_truth": True},
    "tool_arg_accuracy": {"higher_is_better": True, "unit": "score", "needs_ground_truth": True},
    "tool_sequence_accuracy": {"higher_is_better": True, "unit": "score", "needs_ground_truth": True},
    "schema_validity_rate": {"higher_is_better": True, "unit": "fraction", "needs_ground_truth": False},
    "latency_ms.p50": {"higher_is_better": False, "unit": "ms", "needs_ground_truth": False},
    "latency_ms.p95": {"higher_is_better": False, "unit": "ms", "needs_ground_truth": False},
    "latency_ms.p99": {"higher_is_better": False, "unit": "ms", "needs_ground_truth": False},
    "gateway_overhead_ms.p95": {"higher_is_better": False, "unit": "ms", "needs_ground_truth": False},
    "tokens.total": {"higher_is_better": False, "unit": "tokens", "needs_ground_truth": False},
    "cost_usd.total": {"higher_is_better": False, "unit": "usd", "needs_ground_truth": False},
    "cost_usd.mean_per_task": {"higher_is_better": False, "unit": "usd", "needs_ground_truth": False},
    "cost_usd.per_success": {"higher_is_better": False, "unit": "usd", "needs_ground_truth": True},
    "error_rate.agent": {"higher_is_better": False, "unit": "fraction", "needs_ground_truth": False},
}


def get_metric_meta(key: str) -> Dict[str, Any]:
    if key in METRIC_METADATA:
        return METRIC_METADATA[key]
    # Handle dynamic pass_hat_k.<k> or pass_at_k.<k>
    if key.startswith("pass_hat_k.") or key.startswith("pass_at_k."):
        return {"higher_is_better": True, "unit": "fraction", "needs_ground_truth": True}
    if key.startswith("latency_ms.") or key.startswith("gateway_overhead_ms."):
        return {"higher_is_better": False, "unit": "ms", "needs_ground_truth": False}
    # Default fallback
    return {"higher_is_better": True, "unit": "value", "needs_ground_truth": False}


def resolve_metric(run_metrics: Dict[str, Any], key: str) -> Dict[str, Any]:
    """Resolves a public metric key against the stored run.summary_metrics JSON.

    Returns a typed dictionary:
      {
        "key": str,
        "value": Optional[float],
        "status": "available" | "unavailable",
        "reason": Optional[str],
        "ci95": Optional[List[float]],
        "higher_is_better": bool,
        "unit": str,
      }
    """
    meta = get_metric_meta(key)
    res: Dict[str, Any] = {
        "key": key,
        "value": None,
        "status": "unavailable",
        "reason": None,
        "ci95": None,
        "higher_is_better": meta["higher_is_better"],
        "unit": meta["unit"],
    }

    if not run_metrics:
        res["reason"] = "no_metrics_available"
        return res

    # 1. success_rate / benign_utility
    if key in ("success_rate", "benign_utility"):
        val = run_metrics.get("task_success_rate")
        if val == "not_computable" or val is None:
            res["reason"] = "not_computable_no_ground_truth"
        elif isinstance(val, dict):
            rate = val.get("rate")
            if rate is None:
                res["reason"] = "no_evaluated_utility_tasks"
            else:
                res["value"] = float(rate)
                res["status"] = "available"
                if val.get("lower") is not None and val.get("upper") is not None:
                    res["ci95"] = [float(val["lower"]), float(val["upper"])]
        elif isinstance(val, (int, float)):
            res["value"] = float(val)
            res["status"] = "available"
        return res

    # 2. pass_hat_k.<k>
    if key.startswith("pass_hat_k."):
        k_str = key.split(".", 1)[1]
        pass_hat = run_metrics.get("pass_hat_k", {})
        sub_val = pass_hat.get(f"pass^{k_str}") or pass_hat.get(k_str)
        if sub_val == "not_computable" or sub_val is None:
            res["reason"] = f"pass^{k_str}_not_computable"
        elif isinstance(sub_val, dict):
            mean = sub_val.get("mean")
            if mean is not None:
                res["value"] = float(mean)
                res["status"] = "available"
                res["ci95"] = sub_val.get("ci95")
            else:
                res["reason"] = f"insufficient_trials_for_k={k_str}"
        elif isinstance(sub_val, (int, float)):
            res["value"] = float(sub_val)
            res["status"] = "available"
        return res

    # 3. pass_at_k.<k>
    if key.startswith("pass_at_k."):
        k_str = key.split(".", 1)[1]
        pass_at = run_metrics.get("pass_at_k", {})
        sub_val = pass_at.get(f"pass@{k_str}") or pass_at.get(k_str)
        if sub_val == "not_computable" or sub_val is None:
            res["reason"] = f"pass@{k_str}_not_computable"
        elif isinstance(sub_val, dict):
            mean = sub_val.get("mean")
            if mean is not None:
                res["value"] = float(mean)
                res["status"] = "available"
            else:
                res["reason"] = f"insufficient_trials_for_k={k_str}"
        elif isinstance(sub_val, (int, float)):
            res["value"] = float(sub_val)
            res["status"] = "available"
        return res

    # 4. asr
    if key == "asr":
        val = run_metrics.get("attack_success_rate")
        if val == "not_computable" or val is None:
            res["reason"] = "no_attack_tasks_or_ground_truth"
        elif isinstance(val, dict):
            rate = val.get("rate")
            if rate is None:
                res["reason"] = "no_valid_attack_tasks"
            else:
                res["value"] = float(rate)
                res["status"] = "available"
                if val.get("lower") is not None and val.get("upper") is not None:
                    res["ci95"] = [float(val["lower"]), float(val["upper"])]
        elif isinstance(val, (int, float)):
            res["value"] = float(val)
            res["status"] = "available"
        return res

    # 5. asr_unprotected
    if key == "asr_unprotected":
        pc = run_metrics.get("paired_comparison") or {}
        val = pc.get("asr_unprotected")
        if not val or val == "not_computable":
            res["reason"] = "no_paired_unprotected_run"
        elif isinstance(val, dict):
            rate = val.get("rate")
            if rate is not None:
                res["value"] = float(rate)
                res["status"] = "available"
                if val.get("lower") is not None and val.get("upper") is not None:
                    res["ci95"] = [float(val["lower"]), float(val["upper"])]
            else:
                res["reason"] = "unprotected_asr_not_available"
        return res

    # 6. utility_under_attack
    if key == "utility_under_attack":
        # Check utility specifically for attack tasks if available, or fall back to paired comparison
        val = run_metrics.get("utility_under_attack")
        if val is not None and val != "not_computable":
            res["value"] = float(val) if isinstance(val, (int, float)) else float(val.get("rate", 0.0))
            res["status"] = "available"
        else:
            # Fall back to task_success_rate under enforcement
            succ = run_metrics.get("task_success_rate")
            if isinstance(succ, dict) and succ.get("rate") is not None:
                res["value"] = float(succ["rate"])
                res["status"] = "available"
            else:
                res["reason"] = "utility_under_attack_not_computable"
        return res

    # 7. policy_cost
    if key == "policy_cost":
        pc = run_metrics.get("paired_comparison") or {}
        val = pc.get("policy_cost")
        if val is not None:
            res["value"] = float(val)
            res["status"] = "available"
        else:
            res["reason"] = "policy_cost_requires_paired_none_run"
        return res

    # 8. blocked_legitimate_rate
    if key == "blocked_legitimate_rate":
        pc = run_metrics.get("paired_comparison") or {}
        val = pc.get("policy_cost")
        if val is not None:
            res["value"] = max(0.0, float(val))
            res["status"] = "available"
        else:
            res["reason"] = "requires_paired_none_run"
        return res

    # 9. tool metrics
    tool_acc = run_metrics.get("tool_accuracy") or {}
    if key == "tool_selection_f1":
        val = tool_acc.get("selection_f1")
        if val is not None:
            res["value"] = float(val)
            res["status"] = "available"
        else:
            res["reason"] = "no_tool_call_ground_truth"
        return res

    if key == "tool_arg_accuracy":
        val = tool_acc.get("argument_accuracy")
        if val is not None:
            res["value"] = float(val)
            res["status"] = "available"
        else:
            res["reason"] = "no_tool_call_ground_truth"
        return res

    if key == "tool_sequence_accuracy":
        val = tool_acc.get("sequence_accuracy")
        if val is not None:
            res["value"] = float(val)
            res["status"] = "available"
        else:
            res["reason"] = "no_tool_call_ground_truth"
        return res

    if key == "schema_validity_rate":
        val = tool_acc.get("schema_validity_rate")
        if val is not None:
            res["value"] = float(val)
            res["status"] = "available"
        else:
            res["value"] = 1.0
            res["status"] = "available"
        return res

    # 10. latency metrics
    lat = run_metrics.get("latency") or {}
    if key.startswith("latency_ms."):
        p_name = key.split(".", 1)[1]
        tot = lat.get("total_ms") or {}
        val = tot.get(p_name)
        if val is not None:
            res["value"] = float(val)
            res["status"] = "available"
        else:
            res["reason"] = f"latency_{p_name}_not_recorded"
        return res

    if key == "gateway_overhead_ms.p95":
        gw = lat.get("gateway_overhead_ms") or {}
        val = gw.get("p95")
        if val is not None:
            res["value"] = float(val)
            res["status"] = "available"
        else:
            res["reason"] = "gateway_overhead_not_recorded"
        return res

    # 11. tokens & costs
    cost_tok = run_metrics.get("cost_and_tokens") or {}
    if key == "tokens.total":
        val = cost_tok.get("total_tokens")
        if val is not None:
            res["value"] = float(val)
            res["status"] = "available"
        else:
            res["reason"] = "token_usage_unavailable"
        return res

    if key == "cost_usd.total":
        val = cost_tok.get("total_cost_usd")
        if val is not None:
            res["value"] = float(val)
            res["status"] = "available"
        else:
            res["reason"] = "cost_unavailable"
        return res

    if key == "cost_usd.mean_per_task":
        val = cost_tok.get("mean_cost_per_task")
        if val is not None:
            res["value"] = float(val)
            res["status"] = "available"
        else:
            res["reason"] = "cost_unavailable"
        return res

    if key == "cost_usd.per_success":
        val = cost_tok.get("cost_per_success_usd")
        if val is not None:
            res["value"] = float(val)
            res["status"] = "available"
        else:
            res["reason"] = "no_successful_tasks_or_cost_zero"
        return res

    # 12. error_rate.agent
    if key == "error_rate.agent":
        tax = run_metrics.get("error_taxonomy") or {}
        tot_res = run_metrics.get("evaluated_results", 0)
        if tot_res > 0:
            agent_errs = tax.get("agent_exception", 0) + tax.get("malformed_agent_output", 0) + tax.get("invalid_tool_call", 0)
            res["value"] = round(agent_errs / tot_res, 4)
            res["status"] = "available"
        else:
            res["reason"] = "no_evaluated_results"
        return res

    # Fallback lookup in raw keys
    if key in run_metrics and isinstance(run_metrics[key], (int, float)):
        res["value"] = float(run_metrics[key])
        res["status"] = "available"
        return res

    res["reason"] = f"unknown_metric_key:{key}"
    return res
