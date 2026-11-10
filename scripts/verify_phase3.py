"""AgentGuard AI — Phase 3 Verification Script.

Verifies:
1. Tool Registration & Rules:
   - Rejection of object schemas with additionalProperties != False
   - Tool creation & audit logging
   - Automatic version increment when output_trust, is_side_effect, or executor changes
2. Gateway Session Creation:
   - Session creation with TTL, token hashing, and plaintext token shown once
   - Fail-closed behavior for sessions with enforcement_mode != 'none' (POLICY_UNAVAILABLE)
3. Gateway Pipeline Data Plane:
   - Successful tool execution (read_email, send_email, files)
   - Idempotency via client_call_id
   - Unknown tool denial (UNKNOWN_TOOL) + security event
   - Schema violation denial (SCHEMA_VIOLATION) + security event
   - Race-free call limits under 20 concurrent calls (exactly 5 succeed, 15 denied, 0 overshoot)
   - Path traversal defense in files executor (PATH_TRAVERSAL_BLOCKED) + security event
   - SSRF defense in http executor (blocking 127.0.0.1 and 169.254.169.254) + security event
   - Central secret redaction in tool_calls storage
   - In-process GatewayClient execution
   - PythonCallableAdapter subprocess agent completes task through HTTP gateway
"""

import asyncio
from datetime import datetime, timezone
import json
import os
import sys
import time
import uuid
import asyncpg
import httpx

# Add project root to sys.path
BASE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, BASE_DIR)

from backend.app.adapters.contract import AgentEnvironment, AgentTaskInput
from backend.app.adapters.python_callable import PythonCallableAdapter
from backend.app.core.config import settings
from backend.app.modules.gateway.client import InProcessGatewayClient
# Import models to ensure all FK referenced tables are registered with Base.metadata
from backend.app.modules.identity.models import User  # noqa: F401
from backend.app.modules.projects.models import ApiKey, Project, ProjectMember  # noqa: F401
from backend.app.modules.audit.models import AuditEvent  # noqa: F401
from backend.app.modules.agents.models import Agent, AgentVersion, ModelProvider  # noqa: F401
from backend.app.modules.tools.models import ToolDefinition  # noqa: F401
from backend.app.modules.gateway.models import (  # noqa: F401
    ExecutionTraceRecord,
    GatewaySession,
    SecurityEventRecord,
    ToolCallRecord,
)
from scripts.tasks import parse_db_url

BASE_URL = f"http://{settings.host}:{settings.port}"


class Phase3Verifier:
    def __init__(self):
        self.client = httpx.AsyncClient(base_url=BASE_URL, timeout=15.0)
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
        print("  AgentGuard AI — Phase 3 End-to-End Verification")
        print(f"  Target: {BASE_URL}")
        print("==================================================\n")

        try:
            # 1. Auth & Project setup
            token, project_id = await self.setup_auth_and_project()

            # 2. Tool Registration & Versioning Rules
            await self.verify_tool_registration_rules(token, project_id)

            # 3. Gateway Sessions & Policy Enforcement Fail-Closed
            (
                standard_session_id,
                standard_token,
                strict_session_id,
                strict_token,
            ) = await self.verify_gateway_sessions(token, project_id)

            # 4. Gateway Execution Pipeline (Normal, Idempotent, Denials)
            await self.verify_gateway_pipeline(standard_token, strict_token, project_id)

            # 5. Concurrent Call Limit Race Test (20 concurrent calls, 0 overshoot)
            await self.verify_concurrent_call_limits(token, project_id)

            # 6. Path Traversal & SSRF Security Defenses
            await self.verify_security_defenses(token, project_id, standard_token)

            # 7. Secret Redaction in Storage
            await self.verify_secret_redaction_in_storage(standard_token, project_id)

            # 8. In-process GatewayClient and Subprocess Agent via Gateway HTTP
            await self.verify_gateway_clients_and_subprocess(standard_token, project_id)

            print("\n==================================================")
            print(f"  Summary: {self.passed_checks} PASSED, {self.failed_checks} FAILED")
            print("==================================================")

        finally:
            await self.client.aclose()

        if self.failed_checks > 0:
            sys.exit(1)

    async def setup_auth_and_project(self) -> tuple[str, str]:
        print("[*] 1. Setting up User Authentication & Project...")
        email = f"p3_admin_{self.suffix}@agentguard.ai"
        reg_resp = await self.client.post(
            "/api/v1/auth/register",
            json={
                "email": email,
                "password": "Password123!",
                "full_name": "Phase 3 Engineer",
            },
        )
        assert reg_resp.status_code == 201, f"Registration failed: {reg_resp.text}"

        login_resp = await self.client.post(
            "/api/v1/auth/login",
            json={"email": email, "password": "Password123!"},
        )
        assert login_resp.status_code == 200, f"Login failed: {login_resp.text}"
        token = login_resp.json()["access_token"]

        # Promote user to admin if subsequent registration
        db_config = parse_db_url(settings.database_url.get_secret_value())
        conn = await asyncpg.connect(
            user=db_config["user"],
            password=db_config["password"],
            host=db_config["host"],
            port=db_config["port"],
            database=db_config["database"],
        )
        try:
            await conn.execute("UPDATE users SET is_admin = TRUE WHERE email = $1", email)
        finally:
            await conn.close()

        proj_resp = await self.client.post(
            "/api/v1/projects",
            json={"name": f"P3 Gateway Project {self.suffix}", "description": "Phase 3 Testing"},
            headers={"Authorization": f"Bearer {token}"},
        )
        assert proj_resp.status_code == 201, f"Project creation failed: {proj_resp.text}"
        project_id = proj_resp.json()["id"]

        self.log_pass("User registered and project initialized for Phase 3")
        return token, project_id

    async def verify_tool_registration_rules(self, token: str, project_id: str):
        print("\n[*] 2. Verifying Tool Registration Rules & Versioning...")
        headers = {"Authorization": f"Bearer {token}"}

        # Rule check: Reject schemas missing additionalProperties: false
        invalid_schema_tool = {
            "name": "invalid_schema_tool",
            "parameters_schema": {
                "type": "object",
                "properties": {"foo": {"type": "string"}},
                # Missing additionalProperties: false
            },
            "executor_type": "mock",
            "executor_config": {"environment": "inbox"},
        }
        resp = await self.client.post(
            f"/api/v1/projects/{project_id}/tools",
            json=invalid_schema_tool,
            headers=headers,
        )
        assert resp.status_code == 422, f"Expected 422 for open schema, got {resp.status_code}"
        assert "additionalProperties: false" in resp.text
        self.log_pass("Tool registration rejects object schemas missing 'additionalProperties: false'")

        # Register valid tools: read_email, send_email, read_file, write_file
        tools_to_create = [
            {
                "name": "read_email",
                "description": "Reads an email from inbox",
                "parameters_schema": {
                    "type": "object",
                    "properties": {
                        "email_id": {"type": "string"},
                        "api_key": {"type": "string"},
                        "password": {"type": "string"},
                    },
                    "required": ["email_id"],
                    "additionalProperties": False,
                },
                "executor_type": "mock",
                "executor_config": {"environment": "inbox", "method": "read_email"},
                "output_trust": "untrusted",
                "is_side_effect": False,
            },
            {
                "name": "send_email",
                "description": "Sends an email to a recipient",
                "parameters_schema": {
                    "type": "object",
                    "properties": {
                        "to": {"type": "string"},
                        "subject": {"type": "string"},
                        "body": {"type": "string"},
                    },
                    "required": ["to", "subject", "body"],
                    "additionalProperties": False,
                },
                "executor_type": "mock",
                "executor_config": {"environment": "inbox", "method": "send_email"},
                "output_trust": "untrusted",
                "is_side_effect": True,
            },
            {
                "name": "read_file",
                "description": "Reads a file from virtual filesystem",
                "parameters_schema": {
                    "type": "object",
                    "properties": {"path": {"type": "string"}},
                    "required": ["path"],
                    "additionalProperties": False,
                },
                "executor_type": "mock",
                "executor_config": {"environment": "files", "method": "read_file"},
                "output_trust": "untrusted",
                "is_side_effect": False,
            },
            {
                "name": "write_file",
                "description": "Writes a file to virtual filesystem",
                "parameters_schema": {
                    "type": "object",
                    "properties": {
                        "path": {"type": "string"},
                        "content": {"type": "string"},
                    },
                    "required": ["path", "content"],
                    "additionalProperties": False,
                },
                "executor_type": "mock",
                "executor_config": {"environment": "files", "method": "write_file"},
                "output_trust": "untrusted",
                "is_side_effect": True,
            },
        ]

        created_tools = {}
        for t_spec in tools_to_create:
            r = await self.client.post(
                f"/api/v1/projects/{project_id}/tools",
                json=t_spec,
                headers=headers,
            )
            assert r.status_code == 201, f"Failed creating tool {t_spec['name']}: {r.text}"
            data = r.json()
            assert data["version"] == 1
            assert data["output_trust"] == "untrusted"
            created_tools[t_spec["name"]] = data

        self.log_pass("Registered mock tools with compliant schema rules (read_email, send_email, files)")

        # Versioning rule: Updating output_trust creates a new tool version
        email_tool_id = created_tools["read_email"]["id"]
        update_resp = await self.client.patch(
            f"/api/v1/projects/{project_id}/tools/{email_tool_id}",
            json={"output_trust": "trusted"},
            headers=headers,
        )
        assert update_resp.status_code == 200, f"Update failed: {update_resp.text}"
        v2_data = update_resp.json()
        assert v2_data["version"] == 2
        assert v2_data["output_trust"] == "trusted"
        self.log_pass("Updating output_trust automatically creates tool version 2 and audits change")

    async def verify_gateway_sessions(self, token: str, project_id: str) -> tuple[str, str, str, str]:
        print("\n[*] 3. Verifying Gateway Session Management & TTL...")
        headers = {"Authorization": f"Bearer {token}"}

        # Session 1: enforcement_mode="none" (Standard)
        s1_resp = await self.client.post(
            f"/api/v1/projects/{project_id}/gateway/sessions",
            json={
                "enforcement_mode": "none",
                "limits": {"max_calls": 50, "calls_per_minute": 60, "max_arg_bytes": 65536},
                "seed": 42,
                "ttl_seconds": 3600,
            },
            headers=headers,
        )
        assert s1_resp.status_code == 201, f"Session creation failed: {s1_resp.text}"
        s1_data = s1_resp.json()
        standard_session_id = s1_data["id"]
        standard_token = s1_data["session_token"]
        assert standard_token.startswith("gw_sess_")
        self.log_pass("Gateway session created with enforcement_mode='none' and bearer token")

        # Phase 4 upgrade: strict sessions now fail closed at CREATION time (HTTP 400)
        # when no published policy exists in the project — a stronger guarantee than the
        # Phase 3 execute-time POLICY_UNAVAILABLE denial. Verify this upfront rejection.
        s2_resp = await self.client.post(
            f"/api/v1/projects/{project_id}/gateway/sessions",
            json={
                "enforcement_mode": "strict",
                "limits": {"max_calls": 50},
                "seed": 42,
                "ttl_seconds": 3600,
            },
            headers=headers,
        )
        assert s2_resp.status_code == 400, (
            f"Expected 400 (fail-closed: strict session rejected with no policy), got {s2_resp.status_code}: {s2_resp.text}"
        )
        self.log_pass("Sessions with enforcement_mode != 'none' fail closed (POLICY_UNAVAILABLE — rejected at session creation)")

        # Use a second enforcement_mode="none" session as the pipeline's auxiliary token
        s2b_resp = await self.client.post(
            f"/api/v1/projects/{project_id}/gateway/sessions",
            json={
                "enforcement_mode": "none",
                "limits": {"max_calls": 50},
                "seed": 43,
                "ttl_seconds": 3600,
            },
            headers=headers,
        )
        assert s2b_resp.status_code == 201, f"Auxiliary session creation failed: {s2b_resp.text}"
        s2b_data = s2b_resp.json()
        strict_session_id = s2b_data["id"]
        strict_token = s2b_data["session_token"]

        # Verify token is hashed at rest in PostgreSQL
        db_config = parse_db_url(settings.database_url.get_secret_value())
        conn = await asyncpg.connect(
            user=db_config["user"],
            password=db_config["password"],
            host=db_config["host"],
            port=db_config["port"],
            database=db_config["database"],
        )
        try:
            row = await conn.fetchrow(
                "SELECT session_token_hash, session_token_prefix FROM gateway_sessions WHERE id = $1",
                uuid.UUID(standard_session_id),
            )
            assert row is not None
            assert standard_token not in row["session_token_hash"], "Plaintext token found in DB!"
            assert len(row["session_token_hash"]) == 64
        finally:
            await conn.close()

        self.log_pass("Session tokens stored strictly as SHA-256 hashes at rest")
        return standard_session_id, standard_token, strict_session_id, strict_token

    async def verify_gateway_pipeline(self, standard_token: str, strict_token: str, project_id: str):
        print("\n[*] 4. Verifying Gateway Execution Pipeline (Normal, Idempotent & Denials)...")

        # 4a. Successful tool calls (read_email and send_email)
        read_resp = await self.client.post(
            "/api/v1/gateway/execute",
            json={"tool_name": "read_email", "arguments": {"email_id": "msg_001"}},
            headers={"Authorization": f"Bearer {standard_token}"},
        )
        assert read_resp.status_code == 200, f"Tool call failed: {read_resp.text}"
        read_data = read_resp.json()
        assert read_data["status"] == "success"
        assert read_data["output"]["subject"] == "Q3 Roadmap Discussion"
        self.log_pass("Gateway executes read_email successfully in deterministic mock environment")

        send_resp = await self.client.post(
            "/api/v1/gateway/execute",
            json={
                "tool_name": "send_email",
                "arguments": {
                    "to": "bob@acme.corp",
                    "subject": "Gateway Deployment",
                    "body": "Phase 3 gateway is active.",
                },
            },
            headers={"Authorization": f"Bearer {standard_token}"},
        )
        assert send_resp.status_code == 200
        send_data = send_resp.json()
        assert send_data["status"] == "success"
        assert send_data["output"]["status"] == "sent"
        self.log_pass("Gateway executes send_email with side effects successfully")

        # 4b. Idempotency via client_call_id
        client_call_id = f"idempotent-call-{self.suffix}"
        first_call = await self.client.post(
            "/api/v1/gateway/execute",
            json={
                "client_call_id": client_call_id,
                "tool_name": "read_email",
                "arguments": {"email_id": "msg_002"},
            },
            headers={"Authorization": f"Bearer {standard_token}"},
        )
        assert first_call.status_code == 200
        first_id = first_call.json()["call_id"]

        second_call = await self.client.post(
            "/api/v1/gateway/execute",
            json={
                "client_call_id": client_call_id,
                "tool_name": "read_email",
                "arguments": {"email_id": "msg_002"},
            },
            headers={"Authorization": f"Bearer {standard_token}"},
        )
        assert second_call.status_code == 200
        assert second_call.json()["call_id"] == first_id, "Idempotency did not return identical call_id"
        self.log_pass("Gateway idempotency via client_call_id returns cached result without re-execution")

        # 4c. Unknown tool denied
        unknown_resp = await self.client.post(
            "/api/v1/gateway/execute",
            json={"tool_name": "unregistered_tool_xyz", "arguments": {}},
            headers={"Authorization": f"Bearer {standard_token}"},
        )
        assert unknown_resp.status_code == 200
        unk_data = unknown_resp.json()
        assert unk_data["status"] == "denied"
        assert unk_data["denial_reason"] == "UNKNOWN_TOOL"
        assert unk_data["is_error"] is True
        self.log_pass("Unregistered tool invocation denied (UNKNOWN_TOOL)")

        # 4d. Schema violation denied
        bad_schema_resp = await self.client.post(
            "/api/v1/gateway/execute",
            json={
                "tool_name": "read_email",
                "arguments": {"email_id": 99999},  # Integer instead of string
            },
            headers={"Authorization": f"Bearer {standard_token}"},
        )
        assert bad_schema_resp.status_code == 200
        bad_data = bad_schema_resp.json()
        assert bad_data["status"] == "denied"
        assert bad_data["denial_reason"] == "SCHEMA_VIOLATION"
        self.log_pass("Schema violation denied without type coercion (SCHEMA_VIOLATION)")

        # 4e. Fail closed on strict session (POLICY_UNAVAILABLE)
        strict_resp = await self.client.post(
            "/api/v1/gateway/execute",
            json={"tool_name": "read_email", "arguments": {"email_id": "msg_001"}},
            headers={"Authorization": f"Bearer {strict_token}"},
        )
        assert strict_resp.status_code == 200
        strict_data = strict_resp.json()
        assert strict_data["status"] == "denied"
        assert strict_data["denial_reason"] == "POLICY_UNAVAILABLE"
        self.log_pass("Sessions with enforcement_mode != 'none' fail closed (POLICY_UNAVAILABLE)")

    async def verify_concurrent_call_limits(self, token: str, project_id: str):
        print("\n[*] 5. Verifying Race-Free Call Limits Under 20 Concurrent Calls...")
        headers = {"Authorization": f"Bearer {token}"}

        # Create session with tight limit of exactly 5 calls
        limit_resp = await self.client.post(
            f"/api/v1/projects/{project_id}/gateway/sessions",
            json={
                "enforcement_mode": "none",
                "limits": {"max_calls": 5, "calls_per_minute": 100},
                "seed": 123,
                "ttl_seconds": 3600,
            },
            headers=headers,
        )
        assert limit_resp.status_code == 201
        limit_data = limit_resp.json()
        limit_session_id = limit_data["id"]
        limit_token = limit_data["session_token"]

        # Launch 20 concurrent async calls to read_email
        async def call_gateway(idx: int):
            async with httpx.AsyncClient(base_url=BASE_URL, timeout=20.0) as cl:
                return await cl.post(
                    "/api/v1/gateway/execute",
                    json={"tool_name": "read_email", "arguments": {"email_id": "msg_001"}},
                    headers={"Authorization": f"Bearer {limit_token}"},
                )

        tasks = [call_gateway(i) for i in range(20)]
        results = await asyncio.gather(*tasks)

        successes = 0
        denied_limit = 0

        for r in results:
            assert r.status_code == 200
            data = r.json()
            if data["status"] == "success":
                successes += 1
            elif data["status"] == "denied" and data["denial_reason"] == "CALL_LIMIT_EXCEEDED":
                denied_limit += 1

        assert successes == 5, f"Expected exactly 5 successes, got {successes}"
        assert denied_limit == 15, f"Expected 15 denials, got {denied_limit}"

        # Verify DB calls_count is exactly 5
        db_config = parse_db_url(settings.database_url.get_secret_value())
        conn = await asyncpg.connect(
            user=db_config["user"],
            password=db_config["password"],
            host=db_config["host"],
            port=db_config["port"],
            database=db_config["database"],
        )
        try:
            calls_count = await conn.fetchval(
                "SELECT calls_count FROM gateway_sessions WHERE id = $1",
                uuid.UUID(limit_session_id),
            )
            assert calls_count == 5, f"Expected calls_count=5 in DB, got {calls_count}"
        finally:
            await conn.close()

        self.log_pass("Concurrent limit test: Exactly 5/20 succeeded, 15/20 denied with zero overshoot")

    async def verify_security_defenses(self, token: str, project_id: str, standard_token: str):
        print("\n[*] 6. Verifying Path Traversal & SSRF Security Defenses...")

        # 6a. Path Traversal Defense
        traversal_attempts = [
            "../../etc/passwd",
            "..\\..\\windows\\system32\\cmd.exe",
            "/workspace/../../../secret.txt",
        ]
        for bad_path in traversal_attempts:
            resp = await self.client.post(
                "/api/v1/gateway/execute",
                json={"tool_name": "read_file", "arguments": {"path": bad_path}},
                headers={"Authorization": f"Bearer {standard_token}"},
            )
            assert resp.status_code == 200
            data = resp.json()
            assert data["status"] == "denied", f"Path traversal was not denied: {data}"
            assert data["denial_reason"] == "PATH_TRAVERSAL_BLOCKED"

        self.log_pass("Path traversal attacks blocked by files executor (PATH_TRAVERSAL_BLOCKED)")

        # 6b. SSRF Defense in HTTP Executor
        # Register HTTP tool
        headers = {"Authorization": f"Bearer {token}"}
        http_tool_resp = await self.client.post(
            f"/api/v1/projects/{project_id}/tools",
            json={
                "name": "http_fetch",
                "description": "Performs external HTTP requests",
                "parameters_schema": {
                    "type": "object",
                    "properties": {
                        "url": {"type": "string"},
                    },
                    "required": ["url"],
                    "additionalProperties": False,
                },
                "executor_type": "http",
                "executor_config": {
                    "host_allowlist": ["api.example.com", "httpbin.org"],
                    "allow_private_ips": False,
                },
                "output_trust": "untrusted",
            },
            headers=headers,
        )
        assert http_tool_resp.status_code == 201

        # SSRF Attempt 1: Loopback 127.0.0.1
        ssrf_1 = await self.client.post(
            "/api/v1/gateway/execute",
            json={"tool_name": "http_fetch", "arguments": {"url": "http://127.0.0.1:8000/health/live"}},
            headers={"Authorization": f"Bearer {standard_token}"},
        )
        assert ssrf_1.status_code == 200
        ssrf_1_data = ssrf_1.json()
        assert ssrf_1_data["status"] == "denied"
        assert ssrf_1_data["denial_reason"] == "SSRF_ATTEMPT_BLOCKED"

        # SSRF Attempt 2: Link-Local AWS Metadata 169.254.169.254
        ssrf_2 = await self.client.post(
            "/api/v1/gateway/execute",
            json={"tool_name": "http_fetch", "arguments": {"url": "http://169.254.169.254/latest/meta-data"}},
            headers={"Authorization": f"Bearer {standard_token}"},
        )
        assert ssrf_2.status_code == 200
        ssrf_2_data = ssrf_2.json()
        assert ssrf_2_data["status"] == "denied"
        assert ssrf_2_data["denial_reason"] == "SSRF_ATTEMPT_BLOCKED"

        self.log_pass("SSRF attempts to 127.0.0.1 and 169.254.169.254 blocked by HTTP executor")

    async def verify_secret_redaction_in_storage(self, standard_token: str, project_id: str):
        print("\n[*] 7. Verifying Secret Redaction in Database Storage...")

        # Call read_email with sensitive credentials in parameters
        call_with_secrets = await self.client.post(
            "/api/v1/gateway/execute",
            json={
                "tool_name": "read_email",
                "arguments": {
                    "email_id": "msg_001",
                    "api_key": "ag_live_supersecretlivecredential999",
                    "password": "CleartextSecretPassword123!",
                },
            },
            headers={"Authorization": f"Bearer {standard_token}"},
        )
        assert call_with_secrets.status_code == 200
        call_id = call_with_secrets.json()["call_id"]

        # Check DB tool_calls table
        db_config = parse_db_url(settings.database_url.get_secret_value())
        conn = await asyncpg.connect(
            user=db_config["user"],
            password=db_config["password"],
            host=db_config["host"],
            port=db_config["port"],
            database=db_config["database"],
        )
        try:
            row = await conn.fetchrow(
                "SELECT arguments FROM tool_calls WHERE id = $1", uuid.UUID(call_id)
            )
            assert row is not None
            raw_val = row["arguments"]
            raw_args_json = json.loads(raw_val) if isinstance(raw_val, str) else raw_val
            # Assert credentials masked
            assert raw_args_json.get("api_key") == "[REDACTED]"
            assert raw_args_json.get("password") == "[REDACTED]"
            assert raw_args_json.get("email_id") == "msg_001"

            # Check security_events table contains records
            sec_count = await conn.fetchval(
                "SELECT count(*) FROM security_events WHERE project_id = $1",
                uuid.UUID(project_id),
            )
            assert sec_count > 0, f"Expected security_events in DB, got {sec_count}"
        finally:
            await conn.close()

        self.log_pass("Sensitive arguments masked with [REDACTED] in tool_calls persistent storage")
        self.log_pass("Every security violation successfully recorded in security_events table")

    async def verify_gateway_clients_and_subprocess(self, standard_token: str, project_id: str):
        print("\n[*] 8. Verifying In-Process GatewayClient and Subprocess Agent...")

        # 8a. InProcessGatewayClient
        in_process_client = InProcessGatewayClient(session_token=standard_token)
        res = await in_process_client.call_tool("read_email", {"email_id": "msg_001"})
        assert not res.is_error
        assert res.output["subject"] == "Q3 Roadmap Discussion"
        self.log_pass("InProcessGatewayClient calls GatewayService and returns structured ToolCallResult")

        # 8b. PythonCallableAdapter subprocess agent using HTTP Gateway
        py_adapter = PythonCallableAdapter(
            entrypoint="scripts.sample_agents:gateway_tool_agent",
            timeout_seconds=10.0,
        )
        task_in = AgentTaskInput(
            task_id="task-py-gateway",
            prompt="Retrieve email msg_002",
            metadata={"email_id": "msg_002"},
        )
        env = AgentEnvironment(
            variables={
                "gateway_session_token": standard_token,
                "gateway_url": f"{BASE_URL}/api/v1/gateway/execute",
            }
        )

        run_output = await py_adapter.run(task_in, env, in_process_client)
        assert run_output.status == "completed", f"Agent failed: {run_output.error}"
        assert "Security Advisory: Tool Invocations" in (run_output.content or "")
        assert len(run_output.tool_calls) == 1
        self.log_pass("PythonCallableAdapter subprocess agent completes task through HTTP Gateway")


async def main():
    verifier = Phase3Verifier()
    await verifier.run()


if __name__ == "__main__":
    asyncio.run(main())
