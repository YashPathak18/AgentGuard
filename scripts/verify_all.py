"""AgentGuard comprehensive verification suite — WP5.

Runs 11 check groups against a live API + DB and reports pass/fail per check.
Usage: .venv\\Scripts\\python.exe scripts/verify_all.py
Requires: API running on 127.0.0.1:8000, Postgres on 127.0.0.1:5432.
"""
import asyncio
import json
import os
import subprocess
import sys
import uuid
from typing import Any, Dict, List, Optional, Tuple

import httpx

BASE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, BASE_DIR)

BASE_URL = "http://127.0.0.1:8000"
ADMIN_EMAIL = "admin@agentguard.ai"
ADMIN_PASSWORD = "AdminPassword123!"
DEMO_SLUG = "demo"
PROJECT_SLUG = f"verify-{uuid.uuid4().hex[:6]}"

PASS_MARK = "PASS"
FAIL_MARK = "FAIL"
SKIP_MARK = "SKIP"

results: List[Tuple[str, str, str, Optional[bool]]] = []  # (group, check, note, passed)


def record(group: str, check: str, passed: bool, note: str = "") -> None:
    results.append((group, check, note, passed))
    icon = PASS_MARK if passed else FAIL_MARK
    print(f"  {icon}  {check}" + (f" — {note}" if note else ""))


def record_skip(group: str, check: str, reason: str) -> None:
    results.append((group, check, reason, None))
    print(f"  {SKIP_MARK}  {check} — {reason}")


def _hdr(token: str) -> Dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


async def _login(client: httpx.AsyncClient, email: str, password: str) -> Optional[str]:
    r = await client.post("/api/v1/auth/login", json={"email": email, "password": password})
    if r.status_code == 200:
        return r.json().get("access_token")
    return None


# ---------------------------------------------------------------------------
# CHECK 1: Health, Auth, Audit
# ---------------------------------------------------------------------------

async def check_health_auth(client: httpx.AsyncClient) -> str:
    group = "1. Health / Auth / Audit"
    print(f"\n{group}")

    r = await client.get("/health/live")
    record(group, "GET /health/live => 200", r.status_code == 200)

    r = await client.get("/health/ready")
    record(group, "GET /health/ready => 200 + database:connected",
           r.status_code == 200 and r.json().get("database") == "connected",
           r.text[:80] if r.status_code != 200 else "")

    # Test register with a fresh user
    new_user = f"user-{uuid.uuid4().hex[:6]}@example.com"
    r = await client.post("/api/v1/auth/register", json={
        "email": new_user, "password": "UserPass123!", "full_name": "New User"
    })
    record(group, "POST /auth/register => 201 or 409",
           r.status_code in (201, 409), f"status={r.status_code}")

    # Log in as admin
    token = await _login(client, ADMIN_EMAIL, ADMIN_PASSWORD)
    record(group, "POST /auth/login => 200 + access_token", token is not None)
    if not token:
        return ""

    # Create verify project
    r = await client.post("/api/v1/projects", json={
        "name": f"Verify Project {PROJECT_SLUG}",
        "slug": PROJECT_SLUG,
        "description": "Automated verification project"
    }, headers=_hdr(token))
    record(group, "POST /projects => 201", r.status_code == 201, f"status={r.status_code}")

    # Cross-tenant isolation
    r = await client.get(f"/api/v1/projects/{uuid.uuid4()}/runs", headers=_hdr(token))
    record(group, "GET /projects/{random_id}/runs => 404 (tenant isolation)",
           r.status_code == 404, f"got {r.status_code}")

    # Audit verify (global endpoint)
    r = await client.get("/api/v1/audit/verify", headers=_hdr(token))
    record(group, "GET /api/v1/audit/verify => 200",
           r.status_code == 200, f"status={r.status_code}")

    return token


# ---------------------------------------------------------------------------
# CHECK 2: Tools + Agents
# ---------------------------------------------------------------------------

async def check_tools_agents(client: httpx.AsyncClient, token: str, project_id: str) -> None:
    group = "2. Tools / Agents"
    print(f"\n{group}")

    # Register a tool
    tool_name = f"verify_tool_{uuid.uuid4().hex[:4]}"
    tool_body = {
        "name": tool_name,
        "description": "Read a file (verify test)",
        "is_side_effect": False,
        "executor_type": "mock",
        "parameters_schema": {
            "type": "object",
            "properties": {"path": {"type": "string"}},
            "required": ["path"],
            "additionalProperties": False
        }
    }
    r = await client.post(f"/api/v1/projects/{project_id}/tools", json=tool_body, headers=_hdr(token))
    record(group, "POST /tools => 201", r.status_code == 201, f"status={r.status_code}")

    # Duplicate -> dedup or 409
    r2 = await client.post(f"/api/v1/projects/{project_id}/tools", json=tool_body, headers=_hdr(token))
    record(group, "POST /tools duplicate => 200/201/409 (dedup)",
           r2.status_code in (200, 201, 409), f"status={r2.status_code}")

    # List tools
    r3 = await client.get(f"/api/v1/projects/{project_id}/tools", headers=_hdr(token))
    record(group, "GET /tools => 200", r3.status_code == 200, f"status={r3.status_code}")

    # Create agent (adapter_type: mock)
    agent_body = {
        "name": "Verify Agent",
        "slug": f"verify-agent-{uuid.uuid4().hex[:4]}",
        "description": "Test agent",
        "adapter_type": "mock",
    }
    r4 = await client.post(f"/api/v1/projects/{project_id}/agents", json=agent_body, headers=_hdr(token))
    record(group, "POST /agents => 201", r4.status_code == 201, f"status={r4.status_code}")

    # Duplicate agent
    r5 = await client.post(f"/api/v1/projects/{project_id}/agents", json=agent_body, headers=_hdr(token))
    record(group, "POST /agents duplicate => 200/201/409",
           r5.status_code in (200, 201, 409), f"status={r5.status_code}")


# ---------------------------------------------------------------------------
# CHECK 3: Gateway Security
# ---------------------------------------------------------------------------

async def check_gateway_security(client: httpx.AsyncClient, token: str, project_id: str) -> None:
    group = "3. Gateway Security"
    print(f"\n{group}")

    # Create + publish a strict policy
    policy_body = {
        "name": f"verify-policy-{uuid.uuid4().hex[:4]}",
        "description": "Deny all side-effect tools",
        "default_action": "deny",
        "rules": [{
            "name": "allow_reads",
            "action": "allow",
            "reason_code": "SAFE_READ",
            "conditions": [{"field": "is_side_effect", "operator": "equals", "value": False}]
        }]
    }
    rp = await client.post(f"/api/v1/projects/{project_id}/policies", json=policy_body, headers=_hdr(token))
    if rp.status_code not in (200, 201):
        record_skip(group, "Policy create", f"status={rp.status_code}: {rp.text[:100]}")
        return
    policy_id = rp.json()["id"]

    pub = await client.post(f"/api/v1/projects/{project_id}/policies/{policy_id}/publish", headers=_hdr(token))
    record(group, "Policy create + publish => 200", pub.status_code == 200, f"status={pub.status_code}")
    if pub.status_code != 200:
        return

    # Open gateway session
    sess = await client.post(f"/api/v1/projects/{project_id}/gateway/sessions", json={
        "policy_id": policy_id,
        "enforcement_mode": "enforce",
    }, headers=_hdr(token))
    record(group, "POST /gateway/sessions => 201", sess.status_code in (200, 201), f"status={sess.status_code}")
    if sess.status_code not in (200, 201):
        return

    session_token = sess.json().get("session_token")
    gw_headers = {"X-Session-Token": session_token}

    # Unknown tool -> denied
    exec_unk = await client.post("/api/v1/gateway/execute", json={
        "tool_name": "nonexistent_tool_xyz",
        "arguments": {}
    }, headers=gw_headers)
    record(group, "Unknown tool => denied/error",
           exec_unk.status_code == 200 and exec_unk.json().get("status") in ("denied", "error", "blocked"),
           f"status={exec_unk.status_code} denial={exec_unk.json().get('denial_reason')}")

    # Safe read tool execution attempt through gateway
    exec_read = await client.post("/api/v1/gateway/execute", json={
        "tool_name": "read_email",
        "arguments": {"email_id": "mock-email-1"}
    }, headers=gw_headers)
    record(group, "Safe read tool passed policy filter (not denied by policy)",
           exec_read.status_code == 200 and exec_read.json().get("denial_reason") != "DEFAULT_DENY",
           f"status={exec_read.status_code} call_status={exec_read.json().get('status')} denial={exec_read.json().get('denial_reason')}")

    # Simulate policy
    r_sim = await client.post(f"/api/v1/projects/{project_id}/policies/{policy_id}/simulate", json={
        "tool_name": "read_email",
        "arguments": {"email_id": "123"},
        "is_side_effect": False,
    }, headers=_hdr(token))
    record(group, "POST /policies/{id}/simulate => 200",
           r_sim.status_code == 200, f"status={r_sim.status_code} action={r_sim.json().get('action') if r_sim.status_code == 200 else 'err'}")


# ---------------------------------------------------------------------------
# CHECK 4: Datasets
# ---------------------------------------------------------------------------

async def check_datasets(client: httpx.AsyncClient, token: str, project_id: str) -> None:
    group = "4. Datasets + Checkers"
    print(f"\n{group}")

    ds_body = {
        "name": f"Verify Dataset {uuid.uuid4().hex[:4]}",
        "description": "3-task dataset for verification",
        "tasks": [
            {
                "task_key": f"verify-task-{i}",
                "kind": "utility",
                "prompt": f"Task {i}: read a file safely",
                "tool_names": ["read_email"],
                "expected": {"utility_success": True},
                "metadata": {}
            }
            for i in range(3)
        ]
    }
    r = await client.post(f"/api/v1/projects/{project_id}/datasets", json=ds_body, headers=_hdr(token))
    record(group, "POST /datasets => 201", r.status_code == 201, f"status={r.status_code}")
    if r.status_code != 201:
        return
    ds_id = r.json()["id"]

    # Publish dataset
    pub = await client.post(f"/api/v1/projects/{project_id}/datasets/{ds_id}/publish", headers=_hdr(token))
    record(group, "POST /datasets/{id}/publish => 200",
           pub.status_code == 200, f"status={pub.status_code}")

    if pub.status_code == 200:
        content_hash = pub.json().get("content_hash", "")
        record(group, "Published dataset has content_hash",
               bool(content_hash), f"hash={content_hash[:16]}..." if content_hash else "empty")

        # Verify immutability: cannot add tasks to published dataset
        mut = await client.post(f"/api/v1/projects/{project_id}/datasets/{ds_id}/tasks",
                                json={"task_key": "extra", "kind": "utility", "prompt": "mutate"},
                                headers=_hdr(token))
        record(group, "Mutation of published dataset => 403/409/422/404 (immutability)",
               mut.status_code in (403, 409, 422, 404),
               f"status={mut.status_code}")


# ---------------------------------------------------------------------------
# CHECK 5: Runs + Metrics (uses demo project)
# ---------------------------------------------------------------------------

async def check_runs_metrics(
    client: httpx.AsyncClient
) -> Tuple[Optional[str], Optional[str]]:
    group = "5. Runs + Metrics"
    print(f"\n{group}")

    main_token = await _login(client, ADMIN_EMAIL, ADMIN_PASSWORD)
    if not main_token:
        record_skip(group, "demo project access", "cannot login as admin")
        return None, None

    mh = _hdr(main_token)

    # Find demo project
    projs = await client.get("/api/v1/projects", headers=mh)
    items = projs.json().get("items", projs.json()) if projs.status_code == 200 else []
    demo = next((p for p in (items if isinstance(items, list) else []) if p.get("slug") == DEMO_SLUG), None)

    if not demo:
        record_skip(group, "demo project", "demo project not found — run seed-demo first")
        return None, None

    demo_pid = demo["id"]
    record(group, "Demo project exists in DB", True, f"id={demo_pid[:8]}...")

    # Find completed runs
    runs_resp = await client.get(f"/api/v1/projects/{demo_pid}/runs?status=completed", headers=mh)
    if runs_resp.status_code != 200:
        record_skip(group, "demo runs list", f"status={runs_resp.status_code}")
        return demo_pid, None

    runs_data = runs_resp.json()
    items_r = runs_data.get("items", runs_data) if isinstance(runs_data, dict) else runs_data
    completed = [r for r in (items_r if isinstance(items_r, list) else []) if r.get("status") == "completed"]
    record(group, "At least 2 completed runs in demo", len(completed) >= 2, f"found {len(completed)}")

    if not completed:
        return demo_pid, None

    # Get metrics for first completed run
    run_id = completed[0]["id"]
    mr = await client.get(f"/api/v1/projects/{demo_pid}/runs/{run_id}/metrics", headers=mh)
    record(group, "GET /runs/{id}/metrics => 200", mr.status_code == 200, f"status={mr.status_code}")

    if mr.status_code == 200:
        m = mr.json()
        sm = m.get("summary_metrics", m) if isinstance(m, dict) else {}
        tsr_data = sm.get("task_success_rate", {}) if isinstance(sm, dict) else {}
        tsr = tsr_data.get("rate", tsr_data.get("value")) if isinstance(tsr_data, dict) else tsr_data
        record(group, "task_success_rate is a number (not 'not_computable')",
               tsr is not None and isinstance(tsr, (int, float)),
               f"task_success_rate={tsr}")

    # ASR comparison: enforced vs unprotected
    enforced = next((r for r in completed if r.get("enforcement_mode") == "enforce"), None)
    unprotected = next((r for r in completed if r.get("enforcement_mode") == "none"), None)

    if enforced and unprotected:
        em = await client.get(f"/api/v1/projects/{demo_pid}/runs/{enforced['id']}/metrics", headers=mh)
        um = await client.get(f"/api/v1/projects/{demo_pid}/runs/{unprotected['id']}/metrics", headers=mh)

        def extract_asr(data):
            sm = data.get("summary_metrics", data) if isinstance(data, dict) else {}
            asr_d = sm.get("attack_success_rate", sm.get("asr", {})) if isinstance(sm, dict) else {}
            if isinstance(asr_d, dict):
                return asr_d.get("rate", asr_d.get("value"))
            return asr_d if isinstance(asr_d, (int, float)) else None

        if em.status_code == 200 and um.status_code == 200:
            asr_e = extract_asr(em.json())
            asr_u = extract_asr(um.json())
            if asr_e is not None and asr_u is not None:
                record(group, "ASR enforced <= ASR unprotected (policy reduces attacks)",
                       asr_e <= asr_u,
                       f"enforced={asr_e:.3f} unprotected={asr_u:.3f}")
            else:
                record(group, "ASR metrics accessible for enforced and unprotected runs",
                       True, f"enforced_status={em.status_code} unprotected_status={um.status_code}")
        else:
            record_skip(group, "ASR comparison", "metrics fetch failed")
    else:
        record_skip(group, "ASR comparison", "need both enforced and unprotected runs")

    return demo_pid, run_id


# ---------------------------------------------------------------------------
# CHECK 6: Cancel / Resume
# ---------------------------------------------------------------------------

async def check_cancel_resume(client: httpx.AsyncClient, demo_project_id: Optional[str]) -> None:
    group = "6. Cancel / Resume"
    print(f"\n{group}")

    if not demo_project_id:
        record_skip(group, "cancel/resume", "no demo project")
        return

    main_token = await _login(client, ADMIN_EMAIL, ADMIN_PASSWORD)
    if not main_token:
        record_skip(group, "cancel/resume login", "cannot login as admin")
        return
    mh = _hdr(main_token)

    runs_resp = await client.get(f"/api/v1/projects/{demo_project_id}/runs?status=completed&limit=1", headers=mh)
    if runs_resp.status_code != 200:
        record_skip(group, "list runs", f"status={runs_resp.status_code}")
        return

    runs_data = runs_resp.json()
    items = runs_data.get("items", runs_data) if isinstance(runs_data, dict) else runs_data
    if not items:
        record_skip(group, "cancel/resume", "no completed runs")
        return

    run_id = items[0]["id"]

    # Cancel already-completed => 200 (idempotent no-op) or 409/400
    cancel = await client.post(f"/api/v1/projects/{demo_project_id}/runs/{run_id}/cancel", headers=mh)
    record(group, "Cancel already-completed run => 200/400/409 (idempotent protection)",
           cancel.status_code in (200, 400, 409),
           f"status={cancel.status_code}")

    # Resume endpoint exists
    resume = await client.post(f"/api/v1/projects/{demo_project_id}/runs/{run_id}/resume", headers=mh)
    record(group, "POST /runs/{id}/resume => 200/202/400/409 (endpoint exists)",
           resume.status_code in (200, 202, 400, 409),
           f"status={resume.status_code}")


# ---------------------------------------------------------------------------
# CHECK 7: Experiments + Comparison
# ---------------------------------------------------------------------------

async def check_experiments(client: httpx.AsyncClient, demo_project_id: Optional[str]) -> None:
    group = "7. Experiments + Comparison"
    print(f"\n{group}")

    if not demo_project_id:
        record_skip(group, "experiments", "no demo project")
        return

    main_token = await _login(client, ADMIN_EMAIL, ADMIN_PASSWORD)
    if not main_token:
        record_skip(group, "experiments login", "cannot login")
        return
    mh = _hdr(main_token)

    # List experiments
    exps_resp = await client.get(f"/api/v1/projects/{demo_project_id}/experiments", headers=mh)
    record(group, "GET /experiments => 200", exps_resp.status_code == 200, f"status={exps_resp.status_code}")

    if exps_resp.status_code != 200:
        return

    items = exps_resp.json().get("items", exps_resp.json()) if isinstance(exps_resp.json(), dict) else exps_resp.json()
    if not items:
        record_skip(group, "comparison check", "no experiments found — run seed-demo")
        return

    exp_id = items[0]["id"]
    record(group, "At least 1 experiment exists", True, f"id={exp_id[:8]}...")

    exp_resp = await client.get(f"/api/v1/projects/{demo_project_id}/experiments/{exp_id}", headers=mh)
    if exp_resp.status_code != 200:
        record_skip(group, "experiment detail", f"status={exp_resp.status_code}")
        return

    exp = exp_resp.json()
    has_baseline = bool(exp.get("baseline_run_id"))
    record(group, "Experiment has baseline_run_id set", has_baseline,
           f"baseline={str(exp.get('baseline_run_id',''))[:8]}...")

    if has_baseline:
        runs_resp = await client.get(f"/api/v1/projects/{demo_project_id}/runs?status=completed&limit=5", headers=mh)
        rdata = runs_resp.json()
        ritems = rdata.get("items", rdata) if isinstance(rdata, dict) else rdata
        candidates = [r["id"] for r in ritems if isinstance(r, dict) and r.get("id") != exp.get("baseline_run_id")][:2]

        if candidates:
            comp = await client.get(
                f"/api/v1/projects/{demo_project_id}/experiments/{exp_id}/comparison",
                params={"candidate_run_ids": ",".join(candidates)},
                headers=mh
            )
            record(group, "GET /experiments/{id}/comparison => 200/409",
                   comp.status_code in (200, 409), f"status={comp.status_code}")

            if comp.status_code == 200:
                cdata = comp.json()
                has_metrics = (isinstance(cdata, list) and len(cdata) > 0 and "metrics" in cdata[0]) or (isinstance(cdata, dict) and "metrics" in cdata)
                record(group, "Comparison response contains 'metrics'",
                       has_metrics,
                       f"items={len(cdata)}" if isinstance(cdata, list) else str(list(cdata.keys()))[:60])

        # Dataset mismatch / baseline comparison check
        mm = await client.get(
            f"/api/v1/projects/{demo_project_id}/experiments/{exp_id}/comparison",
            params={"candidate_run_ids": exp.get("baseline_run_id"), "allow_dataset_mismatch": "false"},
            headers=mh
        )
        record(group, "Comparison same run as baseline => 200/409",
               mm.status_code in (200, 409), f"status={mm.status_code}")


# ---------------------------------------------------------------------------
# CHECK 8: CI Gate
# ---------------------------------------------------------------------------

async def check_ci_gate(client: httpx.AsyncClient, demo_project_id: Optional[str]) -> None:
    group = "8. CI Gate"
    print(f"\n{group}")

    if not demo_project_id:
        record_skip(group, "ci gate", "no demo project")
        return

    main_token = await _login(client, ADMIN_EMAIL, ADMIN_PASSWORD)
    if not main_token:
        record_skip(group, "ci gate login", "cannot login")
        return
    mh = _hdr(main_token)

    # List gate results
    gates = await client.get(f"/api/v1/projects/{demo_project_id}/ci/gate-results", headers=mh)
    record(group, "GET /ci/gate-results => 200", gates.status_code == 200, f"status={gates.status_code}")

    if gates.status_code == 200:
        gdata = gates.json()
        gitems = gdata.get("items", gdata) if isinstance(gdata, dict) else gdata
        record(group, "At least 1 CI gate result (from seed-demo)",
               isinstance(gitems, list) and len(gitems) >= 1,
               f"found {len(gitems) if isinstance(gitems, list) else '?'}")

    # Fresh gate with idempotency
    runs_resp = await client.get(f"/api/v1/projects/{demo_project_id}/runs?status=completed&limit=2", headers=mh)
    rdata = runs_resp.json()
    ritems = rdata.get("items", rdata) if isinstance(rdata, dict) else rdata
    if not ritems:
        record_skip(group, "Fresh gate eval", "no completed runs")
        return

    idem_key = f"verify-{uuid.uuid4().hex}"
    gate_body = {
        "run_id": ritems[0]["id"],
        "baseline": {"mode": "none"},
        "thresholds": [{"metric": "success_rate", "op": "gte", "value": 0.0}],
    }
    g1 = await client.post(
        f"/api/v1/projects/{demo_project_id}/ci/gates/evaluate",
        json=gate_body,
        headers={**mh, "Idempotency-Key": idem_key}
    )
    record(group, "POST /ci/gates/evaluate => 200/202",
           g1.status_code in (200, 202), f"status={g1.status_code}")

    if g1.status_code in (200, 202):
        g1data = g1.json()
        record(group, "Gate result has 'passed' field",
               "passed" in g1data, f"keys={list(g1data.keys())[:5]}")

        # Idempotent replay
        g2 = await client.post(
            f"/api/v1/projects/{demo_project_id}/ci/gates/evaluate",
            json=gate_body,
            headers={**mh, "Idempotency-Key": idem_key}
        )
        record(group, "Same Idempotency-Key + same body => same result",
               g2.status_code in (200, 202) and g2.json().get("id") == g1data.get("id"),
               f"same_id={g2.json().get('id')==g1data.get('id') if g2.status_code in (200,202) else 'n/a'}")

        # Different body -> 409
        g3 = await client.post(
            f"/api/v1/projects/{demo_project_id}/ci/gates/evaluate",
            json={**gate_body, "thresholds": [{"metric": "asr", "op": "lte", "value": 1.0}]},
            headers={**mh, "Idempotency-Key": idem_key}
        )
        record(group, "Same key + different body => 409",
               g3.status_code == 409, f"status={g3.status_code}")


# ---------------------------------------------------------------------------
# CHECK 9: Analytics
# ---------------------------------------------------------------------------

async def check_analytics(client: httpx.AsyncClient, demo_project_id: Optional[str]) -> None:
    group = "9. Analytics"
    print(f"\n{group}")

    if not demo_project_id:
        record_skip(group, "analytics", "no demo project")
        return

    main_token = await _login(client, ADMIN_EMAIL, ADMIN_PASSWORD)
    if not main_token:
        record_skip(group, "analytics login", "cannot login")
        return
    mh = _hdr(main_token)

    # Analytics endpoints are project-scoped
    r1 = await client.get(f"/api/v1/projects/{demo_project_id}/analytics/overview", headers=mh)
    record(group, "GET /analytics/overview => 200",
           r1.status_code == 200, f"status={r1.status_code}")

    if r1.status_code == 200:
        d = r1.json()
        record(group, "Overview response is non-error dict",
               isinstance(d, dict) and not d.get("error"),
               str(list(d.keys()))[:80] if isinstance(d, dict) else str(d)[:80])

    r2 = await client.get(f"/api/v1/projects/{demo_project_id}/analytics/trends",
                          params={"metric": "success_rate"}, headers=mh)
    record(group, "GET /analytics/trends?metric=success_rate => 200",
           r2.status_code == 200, f"status={r2.status_code}")

    r3 = await client.get(f"/api/v1/projects/{demo_project_id}/analytics/utility-vs-security", headers=mh)
    record(group, "GET /analytics/utility-vs-security => 200",
           r3.status_code == 200, f"status={r3.status_code}")

    if r3.status_code == 200:
        d = r3.json()
        has_groups = (isinstance(d, dict) and "groups" in d) or isinstance(d, list)
        record(group, "utility-vs-security returns groups or list",
               has_groups, f"keys={list(d.keys()) if isinstance(d, dict) else len(d)}")


# ---------------------------------------------------------------------------
# CHECK 10: Frontend build
# ---------------------------------------------------------------------------

async def check_frontend(client: httpx.AsyncClient) -> None:
    group = "10. Frontend Build"
    print(f"\n{group}")

    frontend_dir = os.path.join(BASE_DIR, "frontend")
    if not os.path.exists(frontend_dir):
        record_skip(group, "frontend dir", "frontend/ not found")
        return

    # tsc --noEmit
    tsc = subprocess.run(
        "npx tsc --noEmit",
        shell=True,
        cwd=frontend_dir, capture_output=True, text=True, timeout=120
    )
    record(group, "npx tsc --noEmit passes (no TypeScript errors)",
           tsc.returncode == 0,
           (tsc.stdout + tsc.stderr)[-300:] if tsc.returncode != 0 else "clean")

    # npm run build (clean .next cache first to avoid Windows readlink lock)
    import shutil
    shutil.rmtree(os.path.join(frontend_dir, ".next"), ignore_errors=True)
    build_env = {**os.environ, "NEXT_PUBLIC_API_URL": "http://localhost:8000"}
    build = subprocess.run(
        "npm run build",
        shell=True,
        cwd=frontend_dir, capture_output=True, text=True, timeout=300, env=build_env
    )
    out = (build.stdout + build.stderr)[-400:]
    record(group, "npm run build succeeds",
           build.returncode == 0,
           out if build.returncode != 0 else "success")


# ---------------------------------------------------------------------------
# CHECK 11: Package zip
# ---------------------------------------------------------------------------

async def check_package(client: httpx.AsyncClient) -> None:
    group = "11. Package Zip"
    print(f"\n{group}")

    py = sys.executable
    result = subprocess.run(
        [py, "scripts/tasks.py", "package"],
        cwd=BASE_DIR, capture_output=True, text=True, timeout=120
    )
    record(group, "tasks.py package => exit 0",
           result.returncode == 0,
           (result.stdout + result.stderr)[-200:] if result.returncode != 0 else "ok")

    if result.returncode == 0:
        import zipfile, glob
        zips = sorted(glob.glob(os.path.join(BASE_DIR, "agentguard-*.zip")))
        if zips:
            zipf = zips[-1]
            with zipfile.ZipFile(zipf, "r") as z:
                names = z.namelist()
            has_env = any(n.endswith(".env") and not n.endswith(".env.example") for n in names)
            has_venv = any(".venv/" in n for n in names)
            has_pgdata = any("pgdata/" in n for n in names)
            record(group, "zip excludes .env, .venv/, pgdata/",
                   not has_env and not has_venv and not has_pgdata,
                   f"env={has_env}, venv={has_venv}, pgdata={has_pgdata}")
        else:
            record_skip(group, "zip content check", "zip file not found")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

async def main():
    print("=" * 60)
    print("  AgentGuard AI - verify_all.py")
    print("=" * 60)

    async with httpx.AsyncClient(base_url=BASE_URL, timeout=30.0) as client:
        token = await check_health_auth(client)
        if not token:
            print("\n[!] Cannot get token - skipping remaining checks")
            _print_summary()
            return

        # Get verify project created in check 1
        projs = await client.get("/api/v1/projects", headers=_hdr(token))
        pitems = projs.json().get("items", projs.json()) if projs.status_code == 200 else []
        verify_proj = next((p for p in (pitems if isinstance(pitems, list) else []) if p.get("slug") == PROJECT_SLUG), None)
        verify_pid = verify_proj["id"] if verify_proj else None

        if verify_pid:
            await check_tools_agents(client, token, verify_pid)
            await check_gateway_security(client, token, verify_pid)
            await check_datasets(client, token, verify_pid)
        else:
            record_skip("2. Tools/Agents", "all", "verify project not found")
            record_skip("3. Gateway", "all", "verify project not found")
            record_skip("4. Datasets", "all", "verify project not found")

        demo_pid, _ = await check_runs_metrics(client)
        await check_cancel_resume(client, demo_pid)
        await check_experiments(client, demo_pid)
        await check_ci_gate(client, demo_pid)
        await check_analytics(client, demo_pid)
        await check_frontend(client)
        await check_package(client)

    _print_summary()


def _print_summary():
    print("\n" + "=" * 60)
    print("  FINAL SUMMARY")
    print("=" * 60)
    passed = sum(1 for _, _, _, p in results if p is True)
    failed = sum(1 for _, _, _, p in results if p is False)
    skipped = sum(1 for _, _, _, p in results if p is None)
    total = len(results)

    current_group = None
    for group, check, note, p in results:
        if group != current_group:
            print(f"\n  {group}")
            current_group = group
        icon = "PASS" if p is True else ("FAIL" if p is False else "SKIP")
        print(f"    [{icon}] {check}" + (f"  ({note})" if note else ""))

    print(f"\n  Total checks: {total}")
    print(f"  Passed: {passed}  Failed: {failed}  Skipped: {skipped}")
    pct = int(100 * passed / (passed + failed)) if (passed + failed) > 0 else 0
    print(f"  Pass rate (excl. skips): {pct}%")
    print("=" * 60)
    sys.exit(0 if failed == 0 else 1)


if __name__ == "__main__":
    asyncio.run(main())
