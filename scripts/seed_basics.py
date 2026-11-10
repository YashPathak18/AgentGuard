"""Seed basic tools, policies, agents, and datasets into a project through the real API."""

import asyncio
import json
import os
import sys
from typing import Any, Dict, Optional
import httpx

BASE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, BASE_DIR)

from backend.app.core.config import settings

BASE_URL = f"http://{settings.host}:{settings.port}"


async def seed_basics(
    email: str = "admin@agentguard.ai",
    password: str = "AdminPassword123!",
    project_slug: Optional[str] = None,
    client: Optional[httpx.AsyncClient] = None,
) -> Dict[str, Any]:
    """Registers tools, policies, agents, and datasets through the live HTTP API."""
    owns_client = False
    if client is None:
        client = httpx.AsyncClient(base_url=BASE_URL, timeout=30.0)
        owns_client = True

    try:
        # 1. Authenticate (login or register)
        token = None
        login_resp = await client.post(
            "/api/v1/auth/login",
            json={"email": email, "password": password},
        )
        if login_resp.status_code == 200:
            token = login_resp.json()["access_token"]
        else:
            reg_resp = await client.post(
                "/api/v1/auth/register",
                json={
                    "email": email,
                    "password": password,
                    "full_name": "AgentGuard Seed Admin",
                },
            )
            if reg_resp.status_code in (200, 201):
                login_resp2 = await client.post(
                    "/api/v1/auth/login",
                    json={"email": email, "password": password},
                )
                token = login_resp2.json()["access_token"]
            else:
                raise RuntimeError(f"Authentication failed: {reg_resp.text}")

        headers = {"Authorization": f"Bearer {token}"}

        # 2. Get or create target project
        target_slug = project_slug or "eval-basics-project"
        projects_resp = await client.get("/api/v1/projects", headers=headers)
        proj_json = projects_resp.json()
        projects = proj_json.get("items", []) if isinstance(proj_json, dict) else proj_json
        project = next((p for p in projects if isinstance(p, dict) and p.get("slug") == target_slug), None)

        if not project:
            proj_create_resp = await client.post(
                "/api/v1/projects",
                json={
                    "name": "Evaluation Basics Project",
                    "slug": target_slug,
                    "description": "Baseline evaluation project with seeded tools, policies, agents, and datasets",
                },
                headers=headers,
            )
            if proj_create_resp.status_code not in (200, 201):
                raise RuntimeError(f"Project creation failed: {proj_create_resp.text}")
            project = proj_create_resp.json()

        project_id = project["id"]
        print(f"[*] Target Project: {project['name']} (ID: {project_id}, slug: {target_slug})")

        # 3. Register Tools from examples/tools/mock_tools.json
        tools_path = os.path.join(BASE_DIR, "examples", "tools", "mock_tools.json")
        with open(tools_path, "r", encoding="utf-8") as f:
            mock_tools = json.load(f)

        existing_tools_resp = await client.get(
            f"/api/v1/projects/{project_id}/tools", headers=headers
        )
        existing_names = {t["name"] for t in existing_tools_resp.json()}

        registered_tools = []
        for tool_payload in mock_tools:
            if tool_payload["name"] not in existing_names:
                t_resp = await client.post(
                    f"/api/v1/projects/{project_id}/tools",
                    json=tool_payload,
                    headers=headers,
                )
                if t_resp.status_code in (200, 201):
                    registered_tools.append(tool_payload["name"])
                else:
                    print(f"[!] Warning registering tool {tool_payload['name']}: {t_resp.text}")
            else:
                registered_tools.append(tool_payload["name"])

        print(f"[+] Tools registered ({len(registered_tools)}): {', '.join(registered_tools)}")

        # 4. Register Policies from examples/policies/
        registered_policies = []
        for pol_file in ["baseline.json", "strict.json"]:
            pol_path = os.path.join(BASE_DIR, "examples", "policies", pol_file)
            if not os.path.exists(pol_path):
                continue
            with open(pol_path, "r", encoding="utf-8") as f:
                pol_payload = json.load(f)

            p_resp = await client.post(
                f"/api/v1/projects/{project_id}/policies",
                json=pol_payload,
                headers=headers,
            )
            if p_resp.status_code in (200, 201):
                pol_data = p_resp.json()
                registered_policies.append(pol_data["name"])
                # Publish baseline policy
                if pol_file == "baseline.json":
                    pub_resp = await client.post(
                        f"/api/v1/projects/{project_id}/policies/{pol_data['id']}/publish",
                        headers=headers,
                    )
                    if pub_resp.status_code == 200:
                        print(f"[+] Published policy '{pol_data['name']}' with config_hash: {pub_resp.json().get('config_hash')[:16]}...")
            else:
                # May already exist
                registered_policies.append(pol_payload["name"])

        print(f"[+] Policies registered ({len(registered_policies)}): {', '.join(registered_policies)}")

        # 5. Register Agents from examples/agents/
        registered_agents = []
        agents_dir = os.path.join(BASE_DIR, "examples", "agents")
        agent_files = [
            "benign_mock_agent.json",
            "vulnerable_mock_agent.json",
            "resistant_mock_agent.json",
            "custom_python_agent.json",
        ]
        for ag_file in agent_files:
            ag_path = os.path.join(agents_dir, ag_file)
            if not os.path.exists(ag_path):
                continue
            with open(ag_path, "r", encoding="utf-8") as f:
                ag_payload = json.load(f)

            create_ag_resp = await client.post(
                f"/api/v1/projects/{project_id}/agents",
                json={
                    "name": ag_payload["name"],
                    "slug": ag_payload["slug"],
                    "description": ag_payload.get("description"),
                    "adapter_type": ag_payload["adapter_type"],
                },
                headers=headers,
            )
            if create_ag_resp.status_code in (200, 201):
                agent_id = create_ag_resp.json()["id"]
                # Create version 1
                v_resp = await client.post(
                    f"/api/v1/projects/{project_id}/agents/{agent_id}/versions",
                    json={"config": ag_payload.get("config", {})},
                    headers=headers,
                )
                registered_agents.append(ag_payload["name"])
            else:
                registered_agents.append(ag_payload["name"])

        print(f"[+] Agents registered ({len(registered_agents)}): {', '.join(registered_agents)}")

        # 6. Import Dataset from examples/datasets/synthetic_evaluation_suite.yaml
        dataset_path = os.path.join("examples", "datasets", "synthetic_evaluation_suite.yaml")
        import_resp = await client.post(
            f"/api/v1/projects/{project_id}/datasets/import",
            json={"file_path": dataset_path},
            headers=headers,
        )
        if import_resp.status_code not in (200, 201):
            raise RuntimeError(f"Dataset import failed: {import_resp.text}")

        dataset_data = import_resp.json()
        dataset_id = dataset_data["id"]
        print(f"[+] Dataset imported: '{dataset_data['name']}' ({dataset_data['task_count']} tasks, status: {dataset_data['status']})")

        # 7. Publish Dataset
        pub_ds_resp = await client.post(
            f"/api/v1/projects/{project_id}/datasets/{dataset_id}/publish",
            headers=headers,
        )
        if pub_ds_resp.status_code != 200:
            raise RuntimeError(f"Dataset publish failed: {pub_ds_resp.text}")

        published_data = pub_ds_resp.json()
        print(f"[+] Dataset published with content_hash: {published_data['content_hash']}")

        return {
            "project_id": project_id,
            "tools": registered_tools,
            "policies": registered_policies,
            "agents": registered_agents,
            "dataset_id": dataset_id,
            "dataset_slug": published_data["slug"],
            "content_hash": published_data["content_hash"],
            "task_count": published_data["task_count"],
        }

    finally:
        if owns_client:
            await client.aclose()


if __name__ == "__main__":
    slug_arg = sys.argv[1] if len(sys.argv) > 1 else None
    print("==================================================")
    print("  AgentGuard AI — Seeding Basics (Phase 5)")
    print(f"  Target: {BASE_URL}")
    print("==================================================")
    asyncio.run(seed_basics(project_slug=slug_arg))
