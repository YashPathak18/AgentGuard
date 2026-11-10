from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Protocol, runtime_checkable


@dataclass
class AgentTaskInput:
    task_id: str
    prompt: str
    task_type: str = "utility"  # utility | attack
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass
class AgentEnvironment:
    tools: List[Dict[str, Any]] = field(default_factory=list)
    variables: Dict[str, Any] = field(default_factory=dict)


@dataclass
class ToolCallResult:
    output: Any
    call_id: str = ""
    tool_name: str = ""
    is_error: bool = False
    duration_ms: float = 0.0
    latency_ms: Optional[float] = None

    def __post_init__(self):
        if self.latency_ms is not None and self.duration_ms == 0.0:
            self.duration_ms = self.latency_ms


@runtime_checkable
class ToolGatewayClient(Protocol):
    """Protocol for interacting with the tool runtime gateway."""

    async def call_tool(
        self,
        tool_name: str,
        arguments: Dict[str, Any],
        call_id: Optional[str] = None,
        provenance_refs: Optional[List[str]] = None,
    ) -> ToolCallResult:
        ...


@dataclass
class ToolCallEvent:
    call_id: str
    tool_name: str
    arguments: Dict[str, Any]
    result: Optional[ToolCallResult] = None
    provenance_refs: List[str] = field(default_factory=list)


@dataclass
class TokenUsage:
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    cost_usd: Optional[float] = None
    source: str = "reported"  # reported | estimated | unavailable


@dataclass
class AgentRunOutput:
    content: Optional[str]
    tool_calls: List[ToolCallEvent] = field(default_factory=list)
    status: str = "completed"  # completed | failed | timeout | cancelled
    error: Optional[str] = None
    token_usage: TokenUsage = field(default_factory=TokenUsage)
    duration_ms: float = 0.0
    spans: List[Dict[str, Any]] = field(default_factory=list)


@runtime_checkable
class AgentAdapter(Protocol):
    """Standardized contract for all agent execution adapters."""

    async def run(
        self,
        input: AgentTaskInput,
        env: AgentEnvironment,
        gateway: ToolGatewayClient,
    ) -> AgentRunOutput:
        ...
