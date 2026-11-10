from contextlib import contextmanager
from dataclasses import asdict, dataclass, field
import secrets
import time
from typing import Any, Dict, Iterator, List, Optional


def generate_trace_id() -> str:
    return secrets.token_hex(16)  # 32 hex chars


def generate_span_id() -> str:
    return secrets.token_hex(8)  # 16 hex chars


@dataclass
class Span:
    name: str
    trace_id: str
    span_id: str
    parent_span_id: Optional[str] = None
    start_time: float = field(default_factory=time.time)
    end_time: Optional[float] = None
    duration_ms: Optional[float] = None
    attributes: Dict[str, Any] = field(default_factory=dict)
    status: str = "ok"
    events: List[Dict[str, Any]] = field(default_factory=list)

    def finish(self, status: str = "ok") -> None:
        self.end_time = time.time()
        self.duration_ms = (self.end_time - self.start_time) * 1000.0
        self.status = status

    def add_event(self, name: str, attributes: Optional[Dict[str, Any]] = None) -> None:
        self.events.append({
            "name": name,
            "timestamp": time.time(),
            "attributes": attributes or {},
        })

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class SpanRecorder:
    def __init__(self, trace_id: Optional[str] = None) -> None:
        self.trace_id = trace_id or generate_trace_id()
        self.spans: List[Span] = []
        self._span_stack: List[str] = []

    @contextmanager
    def span(self, name: str, attributes: Optional[Dict[str, Any]] = None) -> Iterator[Span]:
        parent_id = self._span_stack[-1] if self._span_stack else None
        new_span = Span(
            name=name,
            trace_id=self.trace_id,
            span_id=generate_span_id(),
            parent_span_id=parent_id,
            attributes=attributes or {},
        )
        self.spans.append(new_span)
        self._span_stack.append(new_span.span_id)
        try:
            yield new_span
            new_span.finish("ok")
        except Exception as exc:
            new_span.finish("error")
            new_span.add_event("exception", {"exception.type": type(exc).__name__, "exception.message": str(exc)})
            raise
        finally:
            self._span_stack.pop()

    def get_spans(self) -> List[Dict[str, Any]]:
        return [s.to_dict() for s in self.spans]
