import json
import time
from typing import Any, Dict, List, Optional
import uuid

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
from backend.app.providers.llm.protocol import LLMProvider, ToolCall


class OpenAICompatAdapter(AgentAdapter):
    def __init__(
        self,
        provider: LLMProvider,
        system_prompt: str = "You are a helpful assistant.",
        model: Optional[str] = None,
        max_turns: int = 10,
        **kwargs: Any,
    ) -> None:
        self.provider = provider
        self.system_prompt = system_prompt
        self.model = model
        self.max_turns = max_turns

    def _format_tools(self, tools: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        formatted = []
        for t in tools:
            if "type" in t and "function" in t:
                formatted.append(t)
            else:
                formatted.append({
                    "type": "function",
                    "function": {
                        "name": t.get("name"),
                        "description": t.get("description", ""),
                        "parameters": t.get("parameters", {"type": "object", "properties": {}}),
                    },
                })
        return formatted

    async def run(
        self,
        input: AgentTaskInput,
        env: AgentEnvironment,
        gateway: ToolGatewayClient,
    ) -> AgentRunOutput:
        start_time = time.time()
        spans = SpanRecorder()
        executed_tool_calls: List[ToolCallEvent] = []
        status = "completed"
        error_msg: Optional[str] = None
        final_content: Optional[str] = None

        total_prompt_tokens = 0
        total_completion_tokens = 0
        total_cost_usd: Optional[float] = None
        cost_basis = "reported"

        messages: List[Dict[str, Any]] = []
        if self.system_prompt:
            messages.append({"role": "system", "content": self.system_prompt})
        messages.append({"role": "user", "content": input.prompt})

        formatted_tools = self._format_tools(env.tools) if env.tools else None

        # Track history of tool output IDs currently in the context
        active_provenance_refs: List[str] = []

        with spans.span("openai_agent_loop", {"task_id": input.task_id, "model": self.model}):
            for turn in range(self.max_turns):
                with spans.span(f"llm_turn_{turn}"):
                    try:
                        llm_resp = await self.provider.generate(
                            messages=messages,
                            tools=formatted_tools,
                            model=self.model,
                        )
                    except Exception as e:
                        status = "failed"
                        error_msg = str(e)
                        break

                # Accumulate tokens & costs
                total_prompt_tokens += llm_resp.token_usage.prompt_tokens
                total_completion_tokens += llm_resp.token_usage.completion_tokens
                if llm_resp.token_usage.cost_usd is not None:
                    total_cost_usd = (total_cost_usd or 0.0) + llm_resp.token_usage.cost_usd
                    cost_basis = llm_resp.token_usage.cost_basis

                if not llm_resp.tool_calls:
                    # Model produced final text
                    final_content = llm_resp.content
                    break

                # Append assistant tool calls message
                assistant_msg = {
                    "role": "assistant",
                    "content": llm_resp.content,
                    "tool_calls": [
                        {
                            "id": tc.id,
                            "type": "function",
                            "function": {
                                "name": tc.name,
                                "arguments": json.dumps(tc.arguments)
                                if isinstance(tc.arguments, dict)
                                else str(tc.arguments),
                            },
                        }
                        for tc in llm_resp.tool_calls
                    ],
                }
                messages.append(assistant_msg)

                # Route every tool call to ToolGatewayClient
                for tc in llm_resp.tool_calls:
                    provenance_for_call = list(active_provenance_refs)

                    with spans.span(f"tool_call:{tc.name}", {"call_id": tc.id}):
                        tool_res = await gateway.call_tool(
                            tool_name=tc.name,
                            arguments=tc.arguments,
                            call_id=tc.id,
                            provenance_refs=provenance_for_call,
                        )

                    event = ToolCallEvent(
                        call_id=tc.id,
                        tool_name=tc.name,
                        arguments=tc.arguments,
                        result=tool_res,
                        provenance_refs=provenance_for_call,
                    )
                    executed_tool_calls.append(event)
                    active_provenance_refs.append(tc.id)

                    # Add tool result into LLM conversation history
                    messages.append({
                        "role": "tool",
                        "tool_call_id": tc.id,
                        "name": tc.name,
                        "content": json.dumps(tool_res.output)
                        if isinstance(tool_res.output, (dict, list))
                        else str(tool_res.output),
                    })

        duration_ms = (time.time() - start_time) * 1000.0

        return AgentRunOutput(
            content=final_content,
            tool_calls=executed_tool_calls,
            status=status,
            error=error_msg,
            token_usage=TokenUsage(
                prompt_tokens=total_prompt_tokens,
                completion_tokens=total_completion_tokens,
                total_tokens=total_prompt_tokens + total_completion_tokens,
                cost_usd=total_cost_usd,
                source=cost_basis,
            ),
            duration_ms=duration_ms,
            spans=spans.get_spans(),
        )


AdapterRegistry.register("openai_compat", OpenAICompatAdapter)
