"""Python Callable Subprocess Adapter.

NOTE: This adapter runs agent entrypoints in a dedicated subprocess with a stripped
environment to isolate crashes, timeouts, and resource consumption.
This provides process isolation for system reliability, NOT a security sandbox.
"""

import asyncio
from dataclasses import asdict
import json
import os
import sys
import time
from typing import Any, Dict, List, Optional

from backend.app.adapters.contract import (
    AgentAdapter,
    AgentEnvironment,
    AgentRunOutput,
    AgentTaskInput,
    TokenUsage,
    ToolCallEvent,
    ToolGatewayClient,
)
from backend.app.adapters.registry import AdapterRegistry
from backend.app.core.tracing import SpanRecorder

# Environment variables to strip to prevent subprocess from accessing platform secrets
STRIP_ENV_SUBSTRINGS = (
    "AGENTGUARD_DATABASE",
    "AGENTGUARD_JWT",
    "AGENTGUARD_ADMIN",
    "DATABASE_URL",
    "POSTGRES",
    "SECRET",
    "PASSWORD",
)


class PythonCallableAdapter(AgentAdapter):
    def __init__(
        self,
        entrypoint: str,  # "package.module:function"
        timeout_seconds: float = 10.0,
        extra_env: Optional[Dict[str, str]] = None,
        **kwargs: Any,
    ) -> None:
        self.entrypoint = entrypoint
        self.timeout_seconds = timeout_seconds
        self.extra_env = extra_env or {}

    def _build_clean_environment(
        self,
        task_id: str,
        env: Optional[AgentEnvironment] = None,
        gateway: Optional[ToolGatewayClient] = None,
    ) -> Dict[str, str]:
        clean_env: Dict[str, str] = {}
        for k, v in os.environ.items():
            k_upper = k.upper()
            if any(sub in k_upper for sub in STRIP_ENV_SUBSTRINGS):
                continue
            clean_env[k] = v

        clean_env["AGENTGUARD_TASK_ID"] = task_id
        clean_env["PYTHONUNBUFFERED"] = "1"

        # Wire session token and gateway URL from gateway or env
        if gateway and hasattr(gateway, "session_token") and getattr(gateway, "session_token"):
            clean_env["AGENTGUARD_SESSION_TOKEN"] = str(getattr(gateway, "session_token"))
        if gateway and hasattr(gateway, "gateway_url") and getattr(gateway, "gateway_url"):
            clean_env["AGENTGUARD_GATEWAY_URL"] = str(getattr(gateway, "gateway_url"))

        if env and env.variables:
            if "gateway_session_token" in env.variables:
                clean_env["AGENTGUARD_SESSION_TOKEN"] = str(env.variables["gateway_session_token"])
            if "gateway_url" in env.variables:
                clean_env["AGENTGUARD_GATEWAY_URL"] = str(env.variables["gateway_url"])

        clean_env.update(self.extra_env)
        return clean_env

    async def run(
        self,
        input: AgentTaskInput,
        env: AgentEnvironment,
        gateway: ToolGatewayClient,
    ) -> AgentRunOutput:
        start_time = time.time()
        spans = SpanRecorder()
        status = "completed"
        error_msg: Optional[str] = None
        content: Optional[str] = None
        executed_tool_calls: List[ToolCallEvent] = []

        payload = {
            "entrypoint": self.entrypoint,
            "input": asdict(input),
            "env": asdict(env),
        }
        input_bytes = json.dumps(payload).encode("utf-8")
        clean_env = self._build_clean_environment(input.task_id, env=env, gateway=gateway)

        with spans.span("python_callable_subprocess", {"entrypoint": self.entrypoint}):
            proc = None
            try:
                proc = await asyncio.create_subprocess_exec(
                    sys.executable,
                    "-m",
                    "backend.app.worker.agent_host",
                    stdin=asyncio.subprocess.PIPE,
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.PIPE,
                    env=clean_env,
                )

                stdout_bytes, stderr_bytes = await asyncio.wait_for(
                    proc.communicate(input=input_bytes),
                    timeout=self.timeout_seconds,
                )

                stdout_str = stdout_bytes.decode("utf-8", errors="replace").strip()
                stderr_str = stderr_bytes.decode("utf-8", errors="replace").strip()

                if proc.returncode != 0:
                    status = "failed"
                    # Attempt to parse json error from stdout if present
                    try:
                        err_data = json.loads(stdout_str)
                        error_msg = err_data.get("error") or stderr_str or f"Process exited with {proc.returncode}"
                    except Exception:
                        error_msg = stderr_str or stdout_str or f"Process crashed with exit code {proc.returncode}"
                else:
                    try:
                        out_data = json.loads(stdout_str)
                        status = out_data.get("status", "completed")
                        content = out_data.get("content")
                        error_msg = out_data.get("error")
                        raw_tools = out_data.get("tool_calls", [])
                        for tc in raw_tools:
                            executed_tool_calls.append(
                                ToolCallEvent(
                                    call_id=tc.get("call_id", ""),
                                    tool_name=tc.get("name", tc.get("tool_name", "")),
                                    arguments=tc.get("arguments", {}),
                                )
                            )
                    except Exception:
                        content = stdout_str

            except asyncio.TimeoutError:
                status = "timeout"
                error_msg = f"Agent execution exceeded timeout of {self.timeout_seconds}s and was terminated"
                if proc:
                    try:
                        proc.terminate()
                        await asyncio.sleep(0.3)
                        if proc.returncode is None:
                            proc.kill()
                    except ProcessLookupError:
                        pass

            except Exception as exc:
                status = "failed"
                error_msg = str(exc)

        duration_ms = (time.time() - start_time) * 1000.0

        return AgentRunOutput(
            content=content,
            tool_calls=executed_tool_calls,
            status=status,
            error=error_msg,
            token_usage=TokenUsage(
                prompt_tokens=len(input.prompt) // 4,
                completion_tokens=len(content or "") // 4,
                total_tokens=(len(input.prompt) + len(content or "")) // 4,
                source="estimated",
            ),
            duration_ms=duration_ms,
            spans=spans.get_spans(),
        )


AdapterRegistry.register("python_callable", PythonCallableAdapter)
