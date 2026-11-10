import asyncio
import hashlib
import time
from typing import Any, Dict, List, Optional

from backend.app.providers.llm.protocol import (
    LLMProvider,
    LLMResponse,
    TokenUsage,
    ToolCall,
)


class MockProvider(LLMProvider):
    def __init__(
        self,
        canned_responses: Optional[List[Dict[str, Any]]] = None,
        default_model: str = "mock-model-v1",
        seed: int = 42,
        delay_ms: float = 0.0,
    ) -> None:
        self.canned_responses = list(canned_responses or [])
        self.default_model = default_model
        self.seed = seed
        self.delay_ms = delay_ms
        self.call_history: List[Dict[str, Any]] = []

    async def generate(
        self,
        messages: List[Dict[str, Any]],
        tools: Optional[List[Dict[str, Any]]] = None,
        model: Optional[str] = None,
        temperature: float = 0.0,
        **kwargs: Any,
    ) -> LLMResponse:
        start_time = time.time()
        if self.delay_ms > 0:
            await asyncio.sleep(self.delay_ms / 1000.0)

        effective_model = model or self.default_model
        self.call_history.append({
            "messages": messages,
            "tools": tools,
            "model": effective_model,
            "temperature": temperature,
        })

        if self.canned_responses:
            turn = self.canned_responses.pop(0)
            content = turn.get("content")
            raw_tool_calls = turn.get("tool_calls", [])
            tool_calls = [
                ToolCall(
                    id=tc.get("id", f"call_{i}"),
                    name=tc["name"],
                    arguments=tc.get("arguments", {}),
                )
                for i, tc in enumerate(raw_tool_calls)
            ]
        else:
            # Deterministic generation from last user message
            last_msg = messages[-1].get("content", "") if messages else ""
            h = hashlib.sha256(f"{self.seed}:{last_msg}".encode("utf-8")).hexdigest()[:8]
            content = f"Mock response for [{last_msg[:30]}...] (ref:{h})"
            tool_calls = []

        # Token calculation
        prompt_text = " ".join([str(m.get("content", "")) for m in messages])
        prompt_tokens = max(1, len(prompt_text) // 4)
        completion_tokens = max(1, len(content or "") // 4)
        total_tokens = prompt_tokens + completion_tokens

        latency_ms = (time.time() - start_time) * 1000.0

        return LLMResponse(
            content=content,
            tool_calls=tool_calls,
            token_usage=TokenUsage(
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
                total_tokens=total_tokens,
                cost_usd=0.0,
                cost_basis="reported",
            ),
            latency_ms=latency_ms,
            model=effective_model,
        )
