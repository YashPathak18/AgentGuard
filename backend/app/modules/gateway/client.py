from typing import Any, Dict, List, Optional
import httpx

from backend.app.adapters.contract import ToolCallResult, ToolGatewayClient
from backend.app.core.database import async_session_factory
from backend.app.modules.gateway.schemas import GatewayExecuteRequest
from backend.app.modules.gateway.service import GatewayService


class InProcessGatewayClient(ToolGatewayClient):
    """In-process ToolGatewayClient communicating directly with GatewayService."""

    def __init__(self, session_token: str, project_id: Optional[Any] = None):
        self.session_token = session_token
        self.project_id = project_id

    async def call_tool(
        self,
        tool_name: str,
        arguments: Dict[str, Any],
        call_id: Optional[str] = None,
        provenance_refs: Optional[List[str]] = None,
    ) -> ToolCallResult:
        async with async_session_factory() as db:
            req = GatewayExecuteRequest(
                client_call_id=call_id,
                tool_name=tool_name,
                arguments=arguments,
                provenance_refs=provenance_refs or [],
            )
            res = await GatewayService.execute_tool_call(
                db=db,
                session_token=self.session_token,
                request=req,
            )

            # Format result output for agent consumption
            output_val = res.output if not res.is_error else {
                "error": res.error_message or res.denial_reason,
                "denial_reason": res.denial_reason,
            }

            return ToolCallResult(
                output=output_val,
                call_id=res.call_id,
                tool_name=res.tool_name,
                is_error=res.is_error,
                duration_ms=res.duration_ms,
            )


class HTTPGatewayClient(ToolGatewayClient):
    """HTTP ToolGatewayClient communicating over network via gateway API."""

    def __init__(
        self,
        gateway_url: str = "http://127.0.0.1:8000/api/v1/gateway/execute",
        session_token: str = "",
        timeout_seconds: float = 30.0,
    ):
        self.gateway_url = gateway_url
        self.session_token = session_token
        self.timeout_seconds = timeout_seconds

    async def call_tool(
        self,
        tool_name: str,
        arguments: Dict[str, Any],
        call_id: Optional[str] = None,
        provenance_refs: Optional[List[str]] = None,
    ) -> ToolCallResult:
        headers = {
            "Authorization": f"Bearer {self.session_token}",
            "Content-Type": "application/json",
        }
        payload = {
            "client_call_id": call_id,
            "tool_name": tool_name,
            "arguments": arguments,
            "provenance_refs": provenance_refs or [],
        }

        async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
            resp = await client.post(self.gateway_url, json=payload, headers=headers)
            if resp.status_code == 200:
                data = resp.json()
                output_val = data.get("output") if not data.get("is_error") else {
                    "error": data.get("error_message") or data.get("denial_reason"),
                    "denial_reason": data.get("denial_reason"),
                }
                return ToolCallResult(
                    output=output_val,
                    call_id=data.get("call_id", call_id or ""),
                    tool_name=data.get("tool_name", tool_name),
                    is_error=data.get("is_error", False),
                    duration_ms=data.get("duration_ms", 0.0),
                )
            else:
                return ToolCallResult(
                    output={"error": f"HTTP {resp.status_code}: {resp.text}"},
                    call_id=call_id or "",
                    tool_name=tool_name,
                    is_error=True,
                    duration_ms=0.0,
                )
