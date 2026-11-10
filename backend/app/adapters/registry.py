from typing import Any, Callable, Dict, Type

from backend.app.adapters.contract import AgentAdapter


class AdapterRegistry:
    _registry: Dict[str, Type[AgentAdapter] | Callable[..., AgentAdapter]] = {}

    @classmethod
    def register(
        cls, name: str, adapter_factory: Type[AgentAdapter] | Callable[..., AgentAdapter]
    ) -> None:
        cls._registry[name] = adapter_factory

    @classmethod
    def get_adapter(cls, name: str, config: Dict[str, Any]) -> AgentAdapter:
        factory = cls._registry.get(name)
        if not factory:
            raise ValueError(f"Unknown adapter type: '{name}'. Available: {list(cls._registry.keys())}")
        return factory(**config)

    @classmethod
    def create(cls, adapter_type: str, **kwargs) -> AgentAdapter:
        return cls.get_adapter(adapter_type, kwargs)

    @classmethod
    def available_adapters(cls) -> list[str]:
        return list(cls._registry.keys())
