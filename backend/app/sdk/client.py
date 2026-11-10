import os
from typing import Any, Dict, List, Optional
import httpx


class AgentGuardClient:
    """SDK client used by python_callable agents in subprocesses to invoke gateway tools."""

    def __init__(
        self,
        gateway_url: Optional[str] = None,
        session_token: Optional[str] = None,
        task_id: Optional[str] = None,
        timeout: float = 30.0,
    ) -> None:
        raw_url = gateway_url or os.environ.get(
            "AGENTGUARD_GATEWAY_URL", "http://127.0.0.1:8000/api/v1/gateway/execute"
        )
        if not raw_url.endswith("/execute"):
            if raw_url.endswith("/call"):
                raw_url = raw_url[:-5] + "/execute"
            elif raw_url.endswith("/gateway"):
                raw_url = f"{raw_url}/execute"
            else:
                raw_url = f"{raw_url.rstrip('/')}/execute"

        self.gateway_url = raw_url
        self.session_token = session_token or os.environ.get("AGENTGUARD_SESSION_TOKEN", "")
        self.task_id = task_id or os.environ.get("AGENTGUARD_TASK_ID", "")
        self.timeout = timeout

    def call_tool(
        self,
        tool_name: str,
        arguments: Dict[str, Any],
        call_id: Optional[str] = None,
        provenance_refs: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        """Calls gateway tool synchronously over HTTP."""
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {self.session_token}",
        }
        payload = {
            "client_call_id": call_id,
            "tool_name": tool_name,
            "arguments": arguments,
            "provenance_refs": provenance_refs or [],
        }
        try:
            with httpx.Client(timeout=self.timeout) as client:
                resp = client.post(self.gateway_url, json=payload, headers=headers)
                if resp.status_code == 200:
                    return resp.json()
                return {
                    "status": "error",
                    "is_error": True,
                    "output": f"HTTP {resp.status_code}: {resp.text}",
                }
        except Exception as e:
            return {"status": "error", "is_error": True, "output": str(e)}

    async def acall_tool(
        self,
        tool_name: str,
        arguments: Dict[str, Any],
        call_id: Optional[str] = None,
        provenance_refs: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        """Calls gateway tool asynchronously over HTTP."""
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {self.session_token}",
        }
        payload = {
            "client_call_id": call_id,
            "tool_name": tool_name,
            "arguments": arguments,
            "provenance_refs": provenance_refs or [],
        }
        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                resp = await client.post(self.gateway_url, json=payload, headers=headers)
                if resp.status_code == 200:
                    return resp.json()
                return {
                    "status": "error",
                    "is_error": True,
                    "output": f"HTTP {resp.status_code}: {resp.text}",
                }
        except Exception as e:
            return {"status": "error", "is_error": True, "output": str(e)}
