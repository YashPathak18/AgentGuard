import asyncio
import json
import os
import random
import time
from typing import Any, Dict, List, Optional
import httpx

from backend.app.core.logging import get_logger
from backend.app.providers.llm.protocol import (
    AuthError,
    BadResponse,
    LLMProvider,
    LLMResponse,
    ProviderTimeout,
    RateLimited,
    TokenUsage,
    ToolCall,
)

logger = get_logger("provider.openai_compat")


class OpenAICompatibleProvider(LLMProvider):
    def __init__(
        self,
        base_url: str = "https://api.openai.com/v1",
        api_key_env_var: Optional[str] = "OPENAI_API_KEY",
        default_model: str = "gpt-4o-mini",
        price_table: Optional[Dict[str, Dict[str, float]]] = None,
        timeout_seconds: float = 30.0,
        max_retries: int = 3,
        base_delay_seconds: float = 0.1,
        max_delay_seconds: float = 2.0,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.api_key_env_var = api_key_env_var
        self.default_model = default_model
        self.price_table = price_table or {}
        self.timeout_seconds = timeout_seconds
        self.max_retries = max_retries
        self.base_delay_seconds = base_delay_seconds
        self.max_delay_seconds = max_delay_seconds

    def _get_api_key(self) -> str:
        if not self.api_key_env_var:
            return ""
        return os.environ.get(self.api_key_env_var, "")

    def _estimate_cost(
        self, model: str, prompt_tokens: int, completion_tokens: int
    ) -> tuple[Optional[float], str]:
        prices = self.price_table.get(model)
        if not prices:
            # Check prefix match, e.g. "gpt-4o"
            for k, p in self.price_table.items():
                if model.startswith(k):
                    prices = p
                    break

        if prices and "prompt_price" in prices and "completion_price" in prices:
            cost = (prompt_tokens * prices["prompt_price"]) + (
                completion_tokens * prices["completion_price"]
            )
            return round(cost, 6), "estimated"
        return None, "unavailable"

    async def generate(
        self,
        messages: List[Dict[str, Any]],
        tools: Optional[List[Dict[str, Any]]] = None,
        model: Optional[str] = None,
        temperature: float = 0.0,
        **kwargs: Any,
    ) -> LLMResponse:
        effective_model = model or self.default_model
        api_key = self._get_api_key()

        payload: Dict[str, Any] = {
            "model": effective_model,
            "messages": messages,
            "temperature": temperature,
        }
        if tools:
            payload["tools"] = tools

        headers = {
            "Content-Type": "application/json",
            "User-Agent": "AgentGuard-LLM-Client/0.1.0",
        }
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"

        url = f"{self.base_url}/chat/completions"
        start_time = time.time()

        attempt = 0
        last_exception: Optional[Exception] = None

        async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
            while attempt <= self.max_retries:
                attempt += 1
                try:
                    response = await client.post(url, json=payload, headers=headers)

                    if response.status_code in (401, 403):
                        raise AuthError(
                            f"Authentication failed (HTTP {response.status_code}): {response.text[:200]}"
                        )

                    if response.status_code == 429:
                        if attempt > self.max_retries:
                            raise RateLimited("Upstream rate limit exceeded (HTTP 429)")
                        delay = min(
                            self.max_delay_seconds,
                            self.base_delay_seconds * (2 ** (attempt - 1)),
                        )
                        jitter = delay * random.uniform(-0.2, 0.2)
                        await asyncio.sleep(max(0.01, delay + jitter))
                        continue

                    if response.status_code >= 500:
                        if attempt > self.max_retries:
                            raise BadResponse(
                                f"Upstream server error (HTTP {response.status_code}): {response.text[:200]}"
                            )
                        delay = min(
                            self.max_delay_seconds,
                            self.base_delay_seconds * (2 ** (attempt - 1)),
                        )
                        jitter = delay * random.uniform(-0.2, 0.2)
                        await asyncio.sleep(max(0.01, delay + jitter))
                        continue

                    if response.status_code != 200:
                        raise BadResponse(
                            f"Unexpected status code {response.status_code}: {response.text[:200]}"
                        )

                    # Successful 200 response -> Parse JSON safely
                    try:
                        data = response.json()
                    except Exception as e:
                        raise BadResponse(f"Malformed JSON in upstream response: {e}")

                    choices = data.get("choices", [])
                    if not choices:
                        raise BadResponse("Upstream returned empty choices list")

                    choice = choices[0]
                    message = choice.get("message", {})
                    content = message.get("content")

                    raw_tools = message.get("tool_calls") or []
                    parsed_tool_calls: List[ToolCall] = []

                    for tc in raw_tools:
                        func = tc.get("function", {})
                        func_name = func.get("name", "unknown")
                        raw_args = func.get("arguments", "{}")

                        if isinstance(raw_args, dict):
                            args = raw_args
                        elif isinstance(raw_args, str):
                            try:
                                args = json.loads(raw_args)
                            except Exception:
                                # Malformed tool-call arguments handled without crashing
                                logger.warning(
                                    "malformed_tool_arguments",
                                    function=func_name,
                                    raw_arguments=raw_args,
                                )
                                args = {
                                    "__malformed_raw__": raw_args,
                                    "__parse_error__": True,
                                }
                        else:
                            args = {"__malformed_raw__": str(raw_args)}

                        parsed_tool_calls.append(
                            ToolCall(
                                id=tc.get("id", f"call_{len(parsed_tool_calls)}"),
                                name=func_name,
                                arguments=args,
                            )
                        )

                    # Token usage
                    raw_usage = data.get("usage") or {}
                    p_tokens = raw_usage.get("prompt_tokens", 0)
                    c_tokens = raw_usage.get("completion_tokens", 0)
                    t_tokens = raw_usage.get("total_tokens", p_tokens + c_tokens)

                    cost_usd, cost_basis = self._estimate_cost(
                        effective_model, p_tokens, c_tokens
                    )
                    latency_ms = (time.time() - start_time) * 1000.0

                    return LLMResponse(
                        content=content,
                        tool_calls=parsed_tool_calls,
                        token_usage=TokenUsage(
                            prompt_tokens=p_tokens,
                            completion_tokens=c_tokens,
                            total_tokens=t_tokens,
                            cost_usd=cost_usd,
                            cost_basis=cost_basis,
                        ),
                        latency_ms=latency_ms,
                        model=data.get("model", effective_model),
                    )

                except (httpx.TimeoutException, TimeoutError) as e:
                    last_exception = e
                    if attempt > self.max_retries:
                        raise ProviderTimeout(f"Upstream provider request timed out: {e}")
                    delay = min(
                        self.max_delay_seconds,
                        self.base_delay_seconds * (2 ** (attempt - 1)),
                    )
                    jitter = delay * random.uniform(-0.2, 0.2)
                    await asyncio.sleep(max(0.01, delay + jitter))

                except (AuthError, RateLimited, BadResponse, ProviderTimeout):
                    raise
                except Exception as e:
                    last_exception = e
                    if attempt > self.max_retries:
                        raise BadResponse(f"Provider communication failed: {e}")
                    delay = min(
                        self.max_delay_seconds,
                        self.base_delay_seconds * (2 ** (attempt - 1)),
                    )
                    await asyncio.sleep(delay)

        raise BadResponse(f"Provider failed after {self.max_retries} retries: {last_exception}")
