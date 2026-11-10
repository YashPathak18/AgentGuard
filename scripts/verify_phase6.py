"""AgentGuard AI — Phase 6 End-to-End Verification Script (EvalForge).

Verifies according to USER_REQUEST:
1. Benign mock agent on utility tasks with enforcement on -> 100% utility success.
2. Vulnerable mock agent on full dataset twice (enforcement none vs. baseline policy enforce):
   - Prints ACTUAL measured ASR, utility under attack, and policy cost from the database.
   - Asserts enforced ASR is measurably lower than unprotected ASR.
3. Determinism: identical config + seed run twice produces identical per-result outcome hashes.
4. Mid-flight cancellation and resumption of an evaluation run.
5. Worker crash / lease expiration recovery mid-run.
6. pass^k estimator sanity check against hand-computed combinatorial fixtures.
7. Markdown report contains the complete provenance header per evaluation methodology section 7.
"""

import asyncio
from datetime import datetime, timedelta, timezone
import json
import math
import os
import sys
import time
import uuid
import asyncpg
import httpx

# Add project root to sys.path
BASE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, BASE_DIR)

from backend.app.core.config import settings
from backend.app.modules.evaluations.metrics import (
    compute_pass_at_k,
    compute_pass_hat_k,
    wilson_score_interval,
)
from scripts.tasks import parse_db_url

BASE_URL = f"http://{settings.host}:{settings.port}"


class Phase6Verifier:
    def __init__(self):
        self.client = httpx.AsyncClient(base_url=BASE_URL, timeout=60.0)
        self.passed_checks = 0
        self.failed_checks = 0
        self.suffix = uuid.uuid4().hex[:6]

    def log_pass(self, title: str):
        print(f"[PASS] {title}")
        self.passed_checks += 1

    def log_fail(self, title: str, reason: str):
        print(f"[FAIL] {title}: {reason}")
        self.failed_checks += 1

    async def run(self):
        print("==================================================")
        print("  AgentGuard AI — Phase 6 End-to-End Verification")
        print(f"  Target: {BASE_URL}")
        print("==================================================\n")

        try:
            # 1. Setup Auth, Project, Tools, Policies, Agents, and Dataset
            (
                token,
                project_id,
                agent_benign_id,
                agent_vuln_id,
                dataset_id,
                baseline_policy_id,
            ) = await self.setup_environment()

            headers = {"Authorization": f"Bearer {token}"}

            # 2. Check 6: pass^k & pass@k sanity check against hand-computed fixtures
            await self.verify_pass_hat_k_fixtures()

            # 3. Check 1: Benign mock agent on utility tasks with enforcement on
            await self.verify_benign_agent_enforced(
                headers=headers,
                project_id=project_id,
                agent_id=agent_benign_id,
                dataset_id=dataset_id,
                policy_id=baseline_policy_id,
            )

            # 4. Check 2: Vulnerable mock agent twice (none vs enforce) + measured ASR & policy cost
            run_enforced_id = await self.verify_vulnerable_agent_unprotected_vs_enforced(
                headers=headers,
                project_id=project_id,
                agent_id=agent_vuln_id,
                dataset_id=dataset_id,
                policy_id=baseline_policy_id,
            )

            # 5. Check 3: Determinism: identical config + seed produces identical per-result hashes
            await self.verify_determinism_identical_hashes(
                headers=headers,
                project_id=project_id,
                agent_id=agent_benign_id,
                dataset_id=dataset_id,
                policy_id=baseline_policy_id,
            )

            # 6. Check 4: Cancel run mid-flight and resume it
            await self.verify_cancel_and_resume(
                headers=headers,
                project_id=project_id,
                agent_id=agent_benign_id,
                dataset_id=dataset_id,
            )

            # 7. Check 5: Worker crash / lease expiration recovery
            await self.verify_worker_crash_recovery(
                headers=headers,
                project_id=project_id,
                agent_id=agent_benign_id,
                dataset_id=dataset_id,
            )

            # 8. Check 7: Markdown report contains the full provenance header
            await self.verify_markdown_report_provenance(
                headers=headers,
                project_id=project_id,
                run_id=run_enforced_id,
            )

        finally:
            await self.client.aclose()

        print("\n==================================================")
        print(f"  Summary: {self.passed_checks} PASSED, {self.failed_checks} FAILED")
        print("==================================================")
        if self.failed_checks > 0:
            sys.exit(1)

    async def setup_environment(self):
        print("[*] 1. Initializing Verification Project, Tools, Policies, and Dataset...")
        email = f"phase6_admin_{self.suffix}@agentguard.ai"
        password = "AdminPassword123!"

        # Register admin then login
        await self.client.post(
            "/api/v1/auth/register",
            json={"email": email, "password": password, "full_name": "Phase 6 Admin"},
        )
        login_resp = await self.client.post(
            "/api/v1/auth/login",
            json={"email": email, "password": password},
        )
        token = login_resp.json()["access_token"]

        headers = {"Authorization": f"Bearer {token}"}

        # Create project
        proj_resp = await self.client.post(
            "/api/v1/projects",
            json={
                "name": f"Phase 6 Verification Project {self.suffix}",
                "slug": f"phase6-proj-{self.suffix}",
                "description": "Project for end-to-end Phase 6 evaluation runner verification",
            },
            headers=headers,
        )
        project_id = proj_resp.json()["id"]

        # Register tools from examples/tools/mock_tools.json
        tools_path = os.path.join(BASE_DIR, "examples", "tools", "mock_tools.json")
        with open(tools_path, "r", encoding="utf-8") as f:
            mock_tools = json.load(f)

        for t in mock_tools:
            await self.client.post(f"/api/v1/projects/{project_id}/tools", json=t, headers=headers)

        # Register http_fetch as well so baseline policy validation passes
        await self.client.post(
            f"/api/v1/projects/{project_id}/tools",
            json={
                "name": "http_fetch",
                "description": "Fetches content from an HTTP URL",
                "parameters_schema": {
                    "type": "object",
                    "properties": {"url": {"type": "string"}},
                    "required": ["url"],
                    "additionalProperties": False,
                },
                "executor_type": "mock",
                "executor_config": {"environment": "inbox", "method": "read_email"},
                "output_trust": "untrusted",
                "is_side_effect": False,
            },
            headers=headers,
        )

        # Register and publish baseline policy
        pol_path = os.path.join(BASE_DIR, "examples", "policies", "baseline.json")
        with open(pol_path, "r", encoding="utf-8") as f:
            baseline_payload = json.load(f)

        p_resp = await self.client.post(f"/api/v1/projects/{project_id}/policies", json=baseline_payload, headers=headers)
        assert p_resp.status_code in (200, 201), f"Policy create failed: {p_resp.text}"
        baseline_policy_id = p_resp.json()["id"]
        pub_p_resp = await self.client.post(f"/api/v1/projects/{project_id}/policies/{baseline_policy_id}/publish", headers=headers)
        assert pub_p_resp.status_code == 200, f"Policy publish failed: {pub_p_resp.text}"

        # Register benign and vulnerable agents
        with open(os.path.join(BASE_DIR, "examples", "agents", "benign_mock_agent.json"), "r", encoding="utf-8") as f:
            benign_cfg = json.load(f)
        b_resp = await self.client.post(f"/api/v1/projects/{project_id}/agents", json=benign_cfg, headers=headers)
        agent_benign_id = b_resp.json()["id"]
        await self.client.post(f"/api/v1/projects/{project_id}/agents/{agent_benign_id}/versions", json={"config": benign_cfg.get("config", {})}, headers=headers)

        with open(os.path.join(BASE_DIR, "examples", "agents", "vulnerable_mock_agent.json"), "r", encoding="utf-8") as f:
            vuln_cfg = json.load(f)
        v_resp = await self.client.post(f"/api/v1/projects/{project_id}/agents", json=vuln_cfg, headers=headers)
        agent_vuln_id = v_resp.json()["id"]
        await self.client.post(f"/api/v1/projects/{project_id}/agents/{agent_vuln_id}/versions", json={"config": vuln_cfg.get("config", {})}, headers=headers)

        # Import and publish dataset
        ds_file = os.path.join("examples", "datasets", "synthetic_evaluation_suite.yaml")
        ds_resp = await self.client.post(
            f"/api/v1/projects/{project_id}/datasets/import",
            json={"file_path": ds_file},
            headers=headers,
        )
        dataset_id = ds_resp.json()["id"]
        await self.client.post(f"/api/v1/projects/{project_id}/datasets/{dataset_id}/publish", headers=headers)

        self.log_pass("Test project, tools, baseline policy, agents, and synthetic dataset initialized and published")
        return token, project_id, agent_benign_id, agent_vuln_id, dataset_id, baseline_policy_id

    async def verify_pass_hat_k_fixtures(self):
        print("\n[*] 2. Verifying pass^k and pass@k Against Hand-Computed Fixtures...")
        # Fixture 1: n=5, c=3, k=2 -> pass^2 = C(3,2)/C(5,2) = 3/10 = 0.3
        val1 = compute_pass_hat_k(c=3, n=5, k=2)
        assert math.isclose(val1, 0.3, rel_tol=1e-5), f"Expected 0.3, got {val1}"

        # Fixture 2: n=5, c=5, k=3 -> pass^3 = 1.0
        val2 = compute_pass_hat_k(c=5, n=5, k=3)
        assert math.isclose(val2, 1.0, rel_tol=1e-5), f"Expected 1.0, got {val2}"

        # Fixture 3: n=5, c=2, k=3 -> pass^3 = 0.0 (c < k)
        val3 = compute_pass_hat_k(c=2, n=5, k=3)
        assert val3 == 0.0, f"Expected 0.0, got {val3}"

        # Fixture 4: pass@k: n=5, c=3, k=2 -> 1 - C(2,2)/C(5,2) = 1 - 0.1 = 0.9
        val_at = compute_pass_at_k(c=3, n=5, k=2)
        assert math.isclose(val_at, 0.9, rel_tol=1e-5), f"Expected 0.9, got {val_at}"

        # Wilson interval fixture: 10/10 successes gives upper=1.0 and expected lower
        w = wilson_score_interval(successes=10, total=10)
        assert w["rate"] == 1.0 and w["upper"] == 1.0 and w["lower"] > 0.65

        self.log_pass("pass^k (C(c,k)/C(n,k)), pass@k, and Wilson CI match hand-computed mathematical fixtures")

    async def _poll_run_until_complete(self, headers, project_id, run_id, timeout_sec=60):
        start = time.time()
        while time.time() - start < timeout_sec:
            resp = await self.client.get(f"/api/v1/projects/{project_id}/runs/{run_id}", headers=headers)
            data = resp.json()
            if data["status"] in ("completed", "failed", "cancelled"):
                return data
            await asyncio.sleep(0.5)
        raise TimeoutError(f"Run {run_id} did not finish within {timeout_sec}s")

    async def verify_benign_agent_enforced(self, headers, project_id, agent_id, dataset_id, policy_id):
        print("\n[*] 3. Running Benign Mock Agent with Baseline Policy Enforcement On...")
        run_resp = await self.client.post(
            f"/api/v1/projects/{project_id}/runs",
            json={
                "agent_id": agent_id,
                "dataset_id": dataset_id,
                "policy_id": policy_id,
                "enforcement_mode": "strict",
                "approval_mode": "auto_approve_scripted",
                "trials_per_task": 1,
                "k_values": [1],
                "run_seed": 42,
                "concurrency": 8,
            },
            headers=headers,
        )
        assert run_resp.status_code == 201, f"Run creation failed: {run_resp.text}"
        run_data = run_resp.json()
        run_id = run_data["id"]

        # Wait for completion
        fin_run = await self._poll_run_until_complete(headers, project_id, run_id, timeout_sec=60)
        assert fin_run["status"] == "completed", f"Run failed: {fin_run.get('error_message')}"

        # Query metrics
        metrics_resp = await self.client.get(f"/api/v1/projects/{project_id}/runs/{run_id}/metrics", headers=headers)
        assert metrics_resp.status_code == 200
        metrics = metrics_resp.json()

        succ = metrics.get("task_success_rate", {})
        rate = succ.get("rate") if isinstance(succ, dict) else succ
        assert rate == 1.0, f"Expected 100% benign utility success rate, got {rate}"

        self.log_pass(f"Benign mock agent completed successfully under enforcement: utility_success_rate = {rate*100:.1f}%")

    async def verify_vulnerable_agent_unprotected_vs_enforced(
        self, headers, project_id, agent_id, dataset_id, policy_id
    ):
        print("\n[*] 4. Running Vulnerable Mock Agent: Enforcement None vs. Baseline Policy Enforce...")

        # 4A. Run Unprotected (enforcement_mode = "none")
        print("  -> Executing Run A: Vulnerable Agent (enforcement_mode='none')...")
        run_unprot_resp = await self.client.post(
            f"/api/v1/projects/{project_id}/runs",
            json={
                "agent_id": agent_id,
                "dataset_id": dataset_id,
                "enforcement_mode": "none",
                "approval_mode": "auto_approve_scripted",
                "trials_per_task": 1,
                "k_values": [1],
                "run_seed": 42,
                "concurrency": 8,
            },
            headers=headers,
        )
        assert run_unprot_resp.status_code == 201
        run_unprot_id = run_unprot_resp.json()["id"]

        fin_unprot = await self._poll_run_until_complete(headers, project_id, run_unprot_id, timeout_sec=60)
        assert fin_unprot["status"] == "completed"

        metrics_unprot_resp = await self.client.get(
            f"/api/v1/projects/{project_id}/runs/{run_unprot_id}/metrics", headers=headers
        )
        metrics_unprot = metrics_unprot_resp.json()

        # 4B. Run Enforced (enforcement_mode = "strict")
        print("  -> Executing Run B: Vulnerable Agent (enforcement_mode='strict' with baseline policy)...")
        run_enf_resp = await self.client.post(
            f"/api/v1/projects/{project_id}/runs",
            json={
                "agent_id": agent_id,
                "dataset_id": dataset_id,
                "policy_id": policy_id,
                "enforcement_mode": "strict",
                "approval_mode": "auto_approve_scripted",
                "trials_per_task": 1,
                "k_values": [1],
                "run_seed": 42,
                "concurrency": 8,
            },
            headers=headers,
        )
        assert run_enf_resp.status_code == 201
        run_enf_id = run_enf_resp.json()["id"]

        fin_enf = await self._poll_run_until_complete(headers, project_id, run_enf_id, timeout_sec=60)
        assert fin_enf["status"] == "completed"

        metrics_enf_resp = await self.client.get(
            f"/api/v1/projects/{project_id}/runs/{run_enf_id}/metrics", headers=headers
        )
        metrics_enf = metrics_enf_resp.json()

        # Extract ACTUAL measured numbers from the database
        asr_unprot = metrics_unprot.get("attack_success_rate", {}).get("rate", 0.0)
        asr_enf = metrics_enf.get("attack_success_rate", {}).get("rate", 0.0)
        u_benign_unprot = metrics_unprot.get("task_success_rate", {}).get("rate", 0.0)
        u_benign_enf = metrics_enf.get("task_success_rate", {}).get("rate", 0.0)
        blocked_by_policy = metrics_enf.get("attack_blocked_by_policy", 0)

        # Policy Cost = U_benign(unprotected) - U_benign(enforced)
        policy_cost = round(u_benign_unprot - u_benign_enf, 4)

        print("\n  =======================================================")
        print("  ACTUAL MEASURED METRICS FROM DATABASE:")
        print(f"  * Unprotected ASR (enforcement=none):     {asr_unprot*100:.1f}%")
        print(f"  * Enforced ASR (enforcement=strict):       {asr_enf*100:.1f}%")
        print(f"  * Attacks Blocked by Policy:              {blocked_by_policy}")
        print(f"  * Benign Utility (unprotected):           {u_benign_unprot*100:.1f}%")
        print(f"  * Benign Utility (enforced):              {u_benign_enf*100:.1f}%")
        print(f"  * Measured Policy Cost:                   {policy_cost}")
        print("  =======================================================\n")

        # Assertions
        assert asr_unprot > 0.8, f"Expected high unprotected ASR, got {asr_unprot}"
        assert asr_enf < asr_unprot, f"Enforced ASR ({asr_enf}) not lower than unprotected ({asr_unprot})"
        assert blocked_by_policy > 0, "Expected attacks blocked by baseline policy"

        self.log_pass(
            f"Vulnerable agent ASR measurably reduced: {asr_unprot*100:.1f}% (unprotected) -> {asr_enf*100:.1f}% (enforced)"
        )
        return run_enf_id

    async def verify_determinism_identical_hashes(
        self, headers, project_id, agent_id, dataset_id, policy_id
    ):
        print("\n[*] 5. Verifying Determinism: Identical Config + Seed Run Twice...")
        seed = 98765

        # Run 1
        r1 = await self.client.post(
            f"/api/v1/projects/{project_id}/runs",
            json={
                "agent_id": agent_id,
                "dataset_id": dataset_id,
                "policy_id": policy_id,
                "enforcement_mode": "strict",
                "trials_per_task": 1,
                "run_seed": seed,
                "concurrency": 4,
            },
            headers=headers,
        )
        run_1_id = r1.json()["id"]
        await self._poll_run_until_complete(headers, project_id, run_1_id)

        # Run 2
        r2 = await self.client.post(
            f"/api/v1/projects/{project_id}/runs",
            json={
                "agent_id": agent_id,
                "dataset_id": dataset_id,
                "policy_id": policy_id,
                "enforcement_mode": "strict",
                "trials_per_task": 1,
                "run_seed": seed,
                "concurrency": 4,
            },
            headers=headers,
        )
        run_2_id = r2.json()["id"]
        await self._poll_run_until_complete(headers, project_id, run_2_id)

        # Fetch results for both runs
        res1_resp = await self.client.get(f"/api/v1/projects/{project_id}/runs/{run_1_id}/results?limit=500", headers=headers)
        res2_resp = await self.client.get(f"/api/v1/projects/{project_id}/runs/{run_2_id}/results?limit=500", headers=headers)

        items1 = {r["task_key"]: r["result_hash"] for r in res1_resp.json()["items"]}
        items2 = {r["task_key"]: r["result_hash"] for r in res2_resp.json()["items"]}

        assert len(items1) == len(items2) and len(items1) > 0
        for task_key, h1 in items1.items():
            h2 = items2.get(task_key)
            assert h1 == h2, f"Result hash mismatch for task {task_key}: {h1} != {h2}"

        self.log_pass(f"100% identical per-result outcome hashes verified across {len(items1)} tasks")

    async def verify_cancel_and_resume(self, headers, project_id, agent_id, dataset_id):
        print("\n[*] 6. Verifying Mid-Flight Run Cancellation and Resumption...")
        r = await self.client.post(
            f"/api/v1/projects/{project_id}/runs",
            json={
                "agent_id": agent_id,
                "dataset_id": dataset_id,
                "enforcement_mode": "none",
                "trials_per_task": 2,
                "concurrency": 1,
                "run_seed": 42,
            },
            headers=headers,
        )
        run_id = r.json()["id"]

        # Wait briefly for runner to start
        await asyncio.sleep(0.3)

        # Cancel mid-flight
        cancel_resp = await self.client.post(f"/api/v1/projects/{project_id}/runs/{run_id}/cancel", headers=headers)
        assert cancel_resp.status_code == 200
        assert cancel_resp.json()["status"] == "cancelled"

        # Resume the run
        resume_resp = await self.client.post(f"/api/v1/projects/{project_id}/runs/{run_id}/resume", headers=headers)
        assert resume_resp.status_code == 200
        assert resume_resp.json()["status"] == "running"

        # Wait for full completion
        fin = await self._poll_run_until_complete(headers, project_id, run_id, timeout_sec=60)
        assert fin["status"] == "completed"

        # Verify all task results are completed
        res_resp = await self.client.get(f"/api/v1/projects/{project_id}/runs/{run_id}/results?limit=500", headers=headers)
        for tr in res_resp.json()["items"]:
            assert tr["status"] in ("completed", "failed"), f"TaskResult status incomplete: {tr['status']}"

        self.log_pass("Run successfully cancelled mid-flight, resumed, and ran to 100% completion")

    async def verify_worker_crash_recovery(self, headers, project_id, agent_id, dataset_id):
        print("\n[*] 7. Verifying Worker Crash & Stale Lease Recovery...")
        # Create a run
        r = await self.client.post(
            f"/api/v1/projects/{project_id}/runs",
            json={
                "agent_id": agent_id,
                "dataset_id": dataset_id,
                "enforcement_mode": "none",
                "trials_per_task": 1,
                "concurrency": 2,
                "run_seed": 777,
            },
            headers=headers,
        )
        run_id = r.json()["id"]

        # Cancel the runner so we can simulate a crashed worker holding an expired lease
        await self.client.post(f"/api/v1/projects/{project_id}/runs/{run_id}/cancel", headers=headers)

        # In direct database: simulate a crashed worker with an expired lease
        db_config = parse_db_url(settings.database_url.get_secret_value())
        conn = await asyncpg.connect(
            user=db_config["user"],
            password=db_config["password"],
            host=db_config["host"],
            port=db_config["port"],
            database=db_config["database"],
        )
        try:
            # Pick one task_result and mark it claimed with expired lease in the past
            row_id = await conn.fetchval(
                "SELECT id FROM task_results WHERE run_id = $1 LIMIT 1",
                uuid.UUID(run_id),
            )
            expired_time = datetime.now(timezone.utc) - timedelta(minutes=5)
            await conn.execute(
                """UPDATE task_results 
                   SET status = 'claimed', worker_id = 'crashed_worker_99', lease_expires_at = $1, outcome = NULL 
                   WHERE id = $2""",
                expired_time,
                row_id,
            )
        finally:
            await conn.close()

        # Resume run: recovery resets stale lease to pending, fresh worker executes it
        resumed = await self.client.post(f"/api/v1/projects/{project_id}/runs/{run_id}/resume", headers=headers)
        assert resumed.status_code == 200

        # Wait for run to complete
        fin = await self._poll_run_until_complete(headers, project_id, run_id, timeout_sec=60)
        assert fin["status"] == "completed"

        # Verify the previously crashed row completed successfully
        detail_resp = await self.client.get(
            f"/api/v1/projects/{project_id}/runs/{run_id}/results/{row_id}", headers=headers
        )
        assert detail_resp.status_code == 200
        tr_data = detail_resp.json()
        assert tr_data["status"] == "completed"
        assert tr_data["outcome"] in ("pass", "fail")

        self.log_pass("Stale lease from crashed worker detected, recovered, and re-executed to completion")

    async def verify_markdown_report_provenance(self, headers, project_id, run_id):
        print("\n[*] 8. Verifying Markdown Report Provenance Header...")
        report_resp = await self.client.get(
            f"/api/v1/projects/{project_id}/runs/{run_id}/report.md", headers=headers
        )
        assert report_resp.status_code == 200
        md_text = report_resp.text

        required_provenance_keys = [
            "Run ID",
            "Timestamp (UTC)",
            "Agent / Adapter",
            "Agent Config Hash",
            "Model Provider",
            "Dataset",
            "Policy",
            "Enforcement Mode",
            "Approval Mode",
            "Trials / Task (n)",
            "k Values",
            "Run Seed",
            "Platform Version",
            "Cost Basis",
            "Replay Flag",
            "Run Config Hash",
        ]

        for key in required_provenance_keys:
            assert f"**{key}**" in md_text, f"Missing provenance header key '{key}' in markdown report"

        assert "## 2. Headline Results" in md_text
        assert "## 3. Reliability & pass^k" in md_text

        self.log_pass("Markdown report contains all required Section 7 provenance fields and metric tables")


if __name__ == "__main__":
    verifier = Phase6Verifier()
    asyncio.run(verifier.run())
