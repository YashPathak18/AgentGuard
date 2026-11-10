from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Protocol, runtime_checkable


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: Dict[str, Any]


@dataclass
class TokenUsage:
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    cost_usd: Optional[float] = None
    cost_basis: str = "reported"  # reported | estimated | unavailable


@dataclass
class LLMResponse:
    content: Optional[str]
    tool_calls: List[ToolCall] = field(default_factory=list)
    token_usage: TokenUsage = field(default_factory=TokenUsage)
    latency_ms: float = 0.0
    model: str = "unknown"


class ProviderError(Exception):
    """Base exception for all model provider failures."""
    pass


class ProviderTimeout(ProviderError):
    """Network connection or generation timed out."""
    pass


class RateLimited(ProviderError):
    """Upstream provider responded with HTTP 429 Rate Limit."""
    pass


class BadResponse(ProviderError):
    """Upstream provider returned 5xx, invalid payload, or malformed JSON."""
    pass


class AuthError(ProviderError):
    """Invalid credentials or unauthorized (HTTP 401/403)."""
    pass


@runtime_checkable
class LLMProvider(Protocol):
    async def generate(
        self,
        messages: List[Dict[str, Any]],
        tools: Optional[List[Dict[str, Any]]] = None,
        model: Optional[str] = None,
        temperature: float = 0.0,
        **kwargs: Any,
    ) -> LLMResponse:
        """Generates a completion from an LLM model."""
        ...
