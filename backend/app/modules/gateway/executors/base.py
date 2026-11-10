from abc import ABC, abstractmethod
from typing import Any, Dict, Optional


class BaseToolExecutor(ABC):
    @abstractmethod
    async def execute(
        self,
        tool_name: str,
        arguments: Dict[str, Any],
        config: Dict[str, Any],
        session_id: str,
        seed: int = 42,
    ) -> Any:
        """Executes a tool call and returns the output."""
        pass
