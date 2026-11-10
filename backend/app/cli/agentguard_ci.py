"""AgentGuard CI command line tool.

Evaluates an agent evaluation run against regression and absolute thresholds.
Exit codes:
  0: Gate passed
  1: Gate failed
  2: Error (config, network, authentication)
"""

import argparse
import json
import os
import sys
from typing import Any, Dict, Optional
import httpx
import yaml


def print_table(rows: list[list[str]], headers: list[str]) -> None:
    col_widths = [len(h) for h in headers]
    for row in rows:
        for idx, val in enumerate(row):
            col_widths[idx] = max(col_widths[idx], len(str(val)))

    header_line = " | ".join(h.ljust(col_widths[i]) for i, h in enumerate(headers))
    sep_line = "-+-".join("-" * col_widths[i] for i in range(len(headers)))
    print(header_line)
    print(sep_line)
    for row in rows:
        line = " | ".join(str(val).ljust(col_widths[i]) for i, val in enumerate(row))
        print(line)


def main() -> None:
    parser = argparse.ArgumentParser(description="AgentGuard CI Gate Evaluation CLI")
    parser.add_argument("--config", default="agentguard.ci.yaml", help="Path to CI YAML config")
    parser.add_argument("--json", dest="json_output", action="store_true", help="Output raw JSON")
    args = parser.parse_args()

    # 1. Load config
    cfg_path = args.config
    if not os.path.exists(cfg_path):
        print(f"Error: Config file '{cfg_path}' not found", file=sys.stderr)
        sys.exit(2)

    try:
        with open(cfg_path, "r", encoding="utf-8") as f:
            cfg = yaml.safe_load(f)
    except Exception as e:
        print(f"Error: Failed to parse YAML config: {e}", file=sys.stderr)
        sys.exit(2)

    # 2. Extract settings & env
    api_url = os.environ.get("AGENTGUARD_API_URL") or cfg.get("api_url") or "http://127.0.0.1:8000"
    api_key = os.environ.get("AGENTGUARD_API_KEY") or cfg.get("api_key")

    if not api_key:
        print("Error: AGENTGUARD_API_KEY environment variable or config field is required", file=sys.stderr)
        sys.exit(2)

    headers = {
        "X-API-Key": api_key,
        "Content-Type": "application/json",
    }

    project_slug_or_id = cfg.get("project")
    if not project_slug_or_id:
        print("Error: 'project' field required in config", file=sys.stderr)
        sys.exit(2)

    client = httpx.Client(base_url=api_url, timeout=float(cfg.get("timeout_s", 1800)))

    try:
        # 3. Resolve project ID
        proj_resp = client.get("/api/v1/projects", headers=headers)
        if proj_resp.status_code != 200:
            print(f"Error: Failed to query projects (HTTP {proj_resp.status_code}): {proj_resp.text}", file=sys.stderr)
            sys.exit(2)

        projects = proj_resp.json()
        target_project = None
        for p in projects:
            if p["slug"] == project_slug_or_id or str(p["id"]) == project_slug_or_id:
                target_project = p
                break

        if not target_project:
            print(f"Error: Project '{project_slug_or_id}' not found", file=sys.stderr)
            sys.exit(2)

        project_id = target_project["id"]

        # 4. Build Evaluate payload
        # Spec options
        agent_cfg = cfg.get("agent", {})
        ds_cfg = cfg.get("dataset", {})
        pol_cfg = cfg.get("policy", {})

        run_spec = {
            "agent_name": agent_cfg.get("name"),
            "agent_version": agent_cfg.get("version"),
            "dataset_name": ds_cfg.get("name"),
            "policy_name": pol_cfg.get("name") if isinstance(pol_cfg, dict) else pol_cfg,
            "enforcement_mode": cfg.get("enforcement_mode", "enforce"),
            "approval_mode": cfg.get("approval_mode", "auto_approve_scripted"),
            "trials": int(cfg.get("trials", 1)),
            "k_values": cfg.get("k_values", [1]),
            "seed": int(cfg.get("seed", 42)),
        }

        # Baseline options
        base_cfg = cfg.get("baseline", {})
        baseline_spec = {"mode": "none"}
        if isinstance(base_cfg, dict):
            if "run_id" in base_cfg:
                baseline_spec = {"mode": "run_id", "run_id": base_cfg["run_id"]}
            elif "experiment_id" in base_cfg:
                baseline_spec = {"mode": "experiment_baseline", "experiment_id": base_cfg["experiment_id"]}
            elif base_cfg.get("mode"):
                baseline_spec = {"mode": base_cfg["mode"]}
        elif isinstance(base_cfg, str) and base_cfg != "none":
            baseline_spec = {"mode": "run_id", "run_id": base_cfg}

        # Thresholds
        thresholds = cfg.get("thresholds", [])

        eval_payload = {
            "run_spec": run_spec,
            "baseline": baseline_spec,
            "thresholds": thresholds,
            "timeout_s": int(cfg.get("timeout_s", 1800)),
            "ci_metadata": {
                "source": "cli",
                "config_file": cfg_path,
            },
        }

        # 5. POST /ci/gates/evaluate
        eval_resp = client.post(
            f"/api/v1/projects/{project_id}/ci/gates/evaluate",
            json=eval_payload,
            headers=headers,
        )

        if eval_resp.status_code not in (200, 201):
            print(f"Error: Gate evaluation failed (HTTP {eval_resp.status_code}): {eval_resp.text}", file=sys.stderr)
            sys.exit(2)

        gate_res = eval_resp.json()

        if args.json_output:
            print(json.dumps(gate_res, indent=2))
        else:
            print("\n==================================================")
            print("  AgentGuard AI — CI Gate Evaluation Results")
            print("==================================================")
            print(f"Project:  {target_project['name']} ({project_id})")
            print(f"Run ID:   {gate_res['run_id']}")
            print(f"Status:   {gate_res['status'].upper()}")
            print(f"Passed:   {'YES' if gate_res['passed'] else 'NO'}\n")

            headers_tbl = ["Metric", "Type", "Observed", "Threshold", "Passed", "Reason"]
            rows_tbl = []
            for chk in gate_res.get("check_results", []):
                m = chk["metric"]
                t = chk["type"]
                obs = f"{chk['observed']:.4f}" if isinstance(chk["observed"], (int, float)) else str(chk["observed"])
                thr = str(chk["threshold"])
                passed_str = "PASS" if chk["passed"] else "FAIL"
                reason = chk.get("reason") or "-"
                rows_tbl.append([m, t, obs, thr, passed_str, reason])

            print_table(rows_tbl, headers_tbl)
            print("\n" + gate_res.get("summary", ""))

        sys.exit(0 if gate_res.get("passed") else 1)

    except httpx.RequestError as e:
        print(f"Error: Network failure connecting to API: {e}", file=sys.stderr)
        sys.exit(2)
    finally:
        client.close()


if __name__ == "__main__":
    main()
