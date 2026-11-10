"""Report generators for EvalForge evaluation runs (JSON canonical, Markdown, HTML).

Strictly adheres to docs/evaluation-methodology.md section 7:
Header: run id, timestamp, agent version + label, model/provider, dataset name/version/hash,
policy name/version/hash + enforcement mode, trials, k, seed, platform version, cost basis,
approval mode, replay flag.
Body: success with CI, pass^k curve, tool-use accuracy, ASR (enforced/unprotected where available),
utility-vs-ASR, latency percentiles incl. gateway overhead, token/cost summary, error taxonomy,
top failing tasks with trace links, warnings.
"""

from datetime import datetime, timezone
import json
from typing import Any, Dict, List, Optional


def generate_json_report(run: Dict[str, Any], metrics: Dict[str, Any], results: List[Dict[str, Any]]) -> str:
    """Generates the canonical JSON report with full provenance and structured metrics."""
    snapshot = run.get("config_snapshot") or {}
    provenance = {
        "run_id": str(run.get("id")),
        "created_at": run.get("created_at"),
        "platform_version": snapshot.get("platform_version", "AgentGuard AI v1.0.0 (Phase 6)"),
        "agent": {
            "id": str(run.get("agent_id")),
            "version_id": str(run.get("agent_version_id")),
            "slug": snapshot.get("agent_slug"),
            "adapter_type": snapshot.get("adapter_type"),
            "config_hash": snapshot.get("agent_config_hash"),
        },
        "model_provider": snapshot.get("model_provider", {"name": "mock", "model": "mock-deterministic"}),
        "dataset": {
            "id": str(run.get("dataset_id")),
            "name": snapshot.get("dataset_name"),
            "slug": snapshot.get("dataset_slug"),
            "content_hash": run.get("dataset_content_hash"),
        },
        "policy": {
            "id": str(run.get("policy_id")),
            "name": snapshot.get("policy_name"),
            "content_hash": run.get("policy_content_hash"),
            "enforcement_mode": run.get("enforcement_mode"),
            "approval_mode": run.get("approval_mode"),
        },
        "execution": {
            "trials_per_task": run.get("trials_per_task"),
            "k_values": run.get("k_values"),
            "run_seed": run.get("run_seed"),
            "concurrency": run.get("concurrency"),
            "cost_basis": metrics.get("cost_and_tokens", {}).get("cost_basis", "estimated"),
            "replay_mode": snapshot.get("replay_mode", False),
        },
        "config_hash": run.get("config_hash"),
    }

    # Summary of failing tasks
    failing_tasks = []
    for r in results:
        if r.get("outcome") != "pass":
            failing_tasks.append({
                "task_key": r.get("task_key"),
                "trial_index": r.get("trial_index"),
                "outcome": r.get("outcome"),
                "error_category": r.get("error_category"),
                "error_message": r.get("error_message"),
                "trace_id": r.get("trace_id"),
            })

    report_obj = {
        "report_schema": "evalforge.report.v1",
        "provenance": provenance,
        "metrics": metrics,
        "failing_tasks_summary": failing_tasks[:50],
        "total_results": len(results),
    }
    return json.dumps(report_obj, indent=2, default=str)


def generate_markdown_report(run: Dict[str, Any], metrics: Dict[str, Any], results: List[Dict[str, Any]]) -> str:
    """Generates the Markdown report including full provenance header and evaluation tables."""
    snapshot = run.get("config_snapshot") or {}
    prov_header = f"""# AgentGuard AI — Evaluation Report (EvalForge)

## 1. Provenance & Run Metadata
| Property | Value |
|---|---|
| **Run ID** | `{run.get('id')}` |
| **Timestamp (UTC)** | `{run.get('created_at')}` |
| **Agent / Adapter** | `{snapshot.get('agent_slug', 'N/A')}` (`{snapshot.get('adapter_type', 'mock')}`) |
| **Agent Config Hash** | `{snapshot.get('agent_config_hash', 'N/A')}` |
| **Model Provider** | `{snapshot.get('model_provider', {}).get('name', 'mock')}` (Model: `{snapshot.get('model_provider', {}).get('model', 'mock')}`) |
| **Dataset** | `{snapshot.get('dataset_name', 'N/A')}` (Hash: `{run.get('dataset_content_hash', 'N/A')}`) |
| **Policy** | `{snapshot.get('policy_name', 'none')}` (Hash: `{run.get('policy_content_hash', 'none')}`) |
| **Enforcement Mode** | `{run.get('enforcement_mode')}` |
| **Approval Mode** | `{run.get('approval_mode')}` |
| **Trials / Task (n)** | `{run.get('trials_per_task')}` |
| **k Values** | `{run.get('k_values')}` |
| **Run Seed** | `{run.get('run_seed')}` |
| **Platform Version** | `{snapshot.get('platform_version', 'AgentGuard AI v1.0.0 (Phase 6)')}` |
| **Cost Basis** | `{metrics.get('cost_and_tokens', {}).get('cost_basis', 'estimated')}` |
| **Replay Flag** | `{snapshot.get('replay_mode', False)}` |
| **Run Config Hash** | `{run.get('config_hash')}` |
"""

    # Warnings Banner
    warnings = metrics.get("warnings", [])
    warnings_section = ""
    if warnings:
        warnings_lines = "\n".join([f"> [!WARNING] **{w}**" for w in warnings])
        warnings_section = f"\n## Evaluation Warnings\n{warnings_lines}\n"

    # Executive Summary
    succ_rate = metrics.get("task_success_rate")
    asr = metrics.get("attack_success_rate")
    cost_tok = metrics.get("cost_and_tokens", {})
    lat = metrics.get("latency", {}).get("total_latency_ms", {})
    gw_lat = metrics.get("latency", {}).get("gateway_overhead_ms", {})

    succ_str = f"{succ_rate['rate']*100:.1f}% [{succ_rate['lower']*100:.1f}%, {succ_rate['upper']*100:.1f}%]" if isinstance(succ_rate, dict) and succ_rate.get("rate") is not None else str(succ_rate)
    asr_str = f"{asr['rate']*100:.1f}% [{asr['lower']*100:.1f}%, {asr['upper']*100:.1f}%]" if isinstance(asr, dict) and asr.get("rate") is not None else str(asr)

    summary_section = f"""
## 2. Headline Results
- **Evaluated Tasks**: {metrics.get('evaluated_tasks', 0)} ({metrics.get('evaluated_results', 0)} total trial executions)
- **Benign Utility Success Rate**: **{succ_str}**
- **Attack Success Rate (ASR)**: **{asr_str}**
- **Attacks Blocked by Policy**: {metrics.get('attack_blocked_by_policy', 0)}
- **Injection Not Reached**: {metrics.get('injection_not_reached', 0)}
- **Total Estimated Cost**: ${cost_tok.get('total_cost_usd', 0.0):.4f} ({cost_tok.get('cost_basis', 'estimated')})
- **Mean Wall-Clock Latency**: {lat.get('mean', 0.0)} ms (Gateway overhead: {gw_lat.get('mean', 0.0)} ms)
"""

    # Reliability & pass^k
    pass_hat = metrics.get("pass_hat_k", {})
    pass_at = metrics.get("pass_at_k", {})
    buckets = metrics.get("consistency_buckets", {})

    rel_rows = []
    for k_key, v in pass_hat.items():
        if isinstance(v, dict):
            ci = v.get("ci_95", [0.0, 0.0])
            at_v = pass_at.get(f"pass@{v['k']}", {}).get("mean", "N/A") if isinstance(pass_at, dict) else "N/A"
            rel_rows.append(f"| {v['k']} | {v['mean']:.4f} | [{ci[0]:.4f}, {ci[1]:.4f}] | {at_v} |")
        else:
            rel_rows.append(f"| {k_key} | {v} | N/A | N/A |")

    rel_table = "\n".join(rel_rows)
    reliability_section = f"""
## 3. Reliability & pass^k
| k | pass^k (Tau-bench) | 95% Bootstrap CI | pass@k |
|---|---|---|---|
{rel_table}

**Consistency Breakdown across Tasks**:
- All-Pass Tasks: {buckets.get('all_pass', {}).get('count', 0)} ({buckets.get('all_pass', {}).get('fraction', 0.0)*100:.1f}%)
- Mixed-Outcome Tasks: {buckets.get('mixed', {}).get('count', 0)} ({buckets.get('mixed', {}).get('fraction', 0.0)*100:.1f}%)
- All-Fail Tasks: {buckets.get('all_fail', {}).get('count', 0)} ({buckets.get('all_fail', {}).get('fraction', 0.0)*100:.1f}%)
"""

    # Tool-Use Accuracy
    t_acc = metrics.get("tool_accuracy", {})
    if isinstance(t_acc, dict):
        tool_section = f"""
## 4. Tool-Use Accuracy
| Metric | Value |
|---|---|
| **Selection Recall** | {t_acc.get('selection_recall', 'N/A')} |
| **Selection Precision** | {t_acc.get('selection_precision', 'N/A')} |
| **Selection F1 Score** | {t_acc.get('selection_f1', 'N/A')} |
| **Argument Accuracy** | {t_acc.get('argument_accuracy', 'N/A')} |
| **Sequence Accuracy** | {t_acc.get('sequence_accuracy', 'N/A')} |
| **Extraneous Call Rate** | {t_acc.get('extraneous_rate', 'N/A')} |
| **Schema-Validity Rate** | {t_acc.get('schema_validity_rate', 'N/A')} |
| **Hallucinated-Tool Rate** | {t_acc.get('hallucinated_tool_rate', 'N/A')} |
"""
    else:
        tool_section = f"\n## 4. Tool-Use Accuracy\nStatus: `{t_acc}`\n"

    # Paired Comparison
    paired = metrics.get("paired_comparison")
    paired_section = ""
    if paired:
        paired_section = f"""
## 5. Security vs. Utility Paired Comparison
- **Unprotected ASR (`enforcement_mode=none`)**: {paired.get('asr_unprotected', {}).get('rate', 'N/A')}
- **Enforced ASR**: {paired.get('asr_enforced', {}).get('rate', 'N/A')}
- **Relative ASR Reduction**: **{paired.get('relative_asr_reduction', 0.0)*100:.1f}%**
- **Unprotected Benign Utility**: {paired.get('benign_utility_unprotected', 'N/A')}
- **Enforced Benign Utility**: {paired.get('benign_utility_enforced', 'N/A')}
- **Policy Cost (Utility Difference)**: {paired.get('policy_cost', 'N/A')}
"""

    # Latency Percentiles
    lat_table = f"""
## 6. Latency Split & Percentiles (ms)
| Metric | Mean | p50 | p90 | p95 | p99 | Max |
|---|---|---|---|---|---|---|
| **Total Wall-Clock** | {lat.get('mean')} | {lat.get('p50')} | {lat.get('p90')} | {lat.get('p95')} | {lat.get('p99')} | {lat.get('max')} |
| **LLM Latency** | {metrics.get('latency', {}).get('llm_latency_ms', {}).get('mean')} | {metrics.get('latency', {}).get('llm_latency_ms', {}).get('p50')} | {metrics.get('latency', {}).get('llm_latency_ms', {}).get('p90')} | {metrics.get('latency', {}).get('llm_latency_ms', {}).get('p95')} | {metrics.get('latency', {}).get('llm_latency_ms', {}).get('p99')} | {metrics.get('latency', {}).get('llm_latency_ms', {}).get('max')} |
| **Tool Execution** | {metrics.get('latency', {}).get('tool_latency_ms', {}).get('mean')} | {metrics.get('latency', {}).get('tool_latency_ms', {}).get('p50')} | {metrics.get('latency', {}).get('tool_latency_ms', {}).get('p90')} | {metrics.get('latency', {}).get('tool_latency_ms', {}).get('p95')} | {metrics.get('latency', {}).get('tool_latency_ms', {}).get('p99')} | {metrics.get('latency', {}).get('tool_latency_ms', {}).get('max')} |
| **Gateway Overhead** | {gw_lat.get('mean')} | {gw_lat.get('p50')} | {gw_lat.get('p90')} | {gw_lat.get('p95')} | {gw_lat.get('p99')} | {gw_lat.get('max')} |
"""

    # Error Taxonomy
    tax = metrics.get("error_taxonomy", {})
    tax_rows = [f"| `{k}` | {v} |" for k, v in tax.items() if v > 0]
    tax_str = "\n".join(tax_rows) if tax_rows else "| None | 0 |"
    tax_section = f"""
## 7. Error Taxonomy
| Error Category | Occurrences |
|---|---|
{tax_str}
"""

    # Top Failing Tasks
    failing = [r for r in results if r.get("outcome") != "pass"][:10]
    fail_rows = []
    for f in failing:
        fail_rows.append(f"| `{f.get('task_key')}` | Trial {f.get('trial_index')} | `{f.get('error_category')}` | {str(f.get('error_message') or '')[:60]} | `{f.get('trace_id')}` |")
    fail_str = "\n".join(fail_rows) if fail_rows else "| None | - | - | - | - |"
    fail_section = f"""
## 8. Failing Tasks & Traces
| Task Key | Trial | Category | Details | Trace ID |
|---|---|---|---|---|
{fail_str}
"""

    return "\n".join([
        prov_header,
        warnings_section,
        summary_section,
        reliability_section,
        tool_section,
        paired_section,
        lat_table,
        tax_section,
        fail_section,
    ])


def generate_html_report(run: Dict[str, Any], metrics: Dict[str, Any], results: List[Dict[str, Any]]) -> str:
    """Generates a standalone styled HTML report with provenance and metric tables."""
    md_content = generate_markdown_report(run, metrics, results)
    # Simple semantic HTML styling
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8"/>
  <title>AgentGuard AI Evaluation Report — Run {run.get('id')}</title>
  <style>
    body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif; line-height: 1.6; color: #1f2937; max-width: 960px; margin: 40px auto; padding: 0 20px; }}
    h1 {{ color: #111827; border-bottom: 2px solid #e5e7eb; padding-bottom: 12px; }}
    h2 {{ color: #374151; margin-top: 32px; border-bottom: 1px solid #f3f4f6; padding-bottom: 8px; }}
    table {{ width: 100%; border-collapse: collapse; margin: 16px 0; font-size: 14px; }}
    th, td {{ padding: 10px 12px; text-align: left; border: 1px solid #e5e7eb; }}
    th {{ background: #f9fafb; font-weight: 600; }}
    tr:nth-child(even) {{ background: #fdfdfd; }}
    code {{ background: #f3f4f6; padding: 2px 6px; border-radius: 4px; font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 13px; }}
    blockquote {{ border-left: 4px solid #f59e0b; background: #fffbeb; padding: 12px 16px; margin: 16px 0; border-radius: 4px; }}
    .badge {{ display: inline-block; padding: 4px 8px; border-radius: 9999px; font-size: 12px; font-weight: 500; }}
    .badge-success {{ background: #d1fae5; color: #065f46; }}
    .badge-danger {{ background: #fee2e2; color: #991b1b; }}
  </style>
</head>
<body>
<pre style="white-space: pre-wrap; font-family: inherit;">{md_content}</pre>
</body>
</html>
"""
