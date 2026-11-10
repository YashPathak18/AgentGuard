import base64
import json
from typing import Any, Generic, List, Optional, TypeVar
from pydantic import BaseModel

T = TypeVar("T")


class PaginatedResponse(BaseModel, Generic[T]):
    items: List[T]
    next_cursor: Optional[str] = None
    has_more: bool = False
    total_count: Optional[int] = None


def encode_cursor(data: Any) -> str:
    raw_str = json.dumps(data)
    return base64.urlsafe_b64encode(raw_str.encode("utf-8")).decode("utf-8")


def decode_cursor(cursor_str: str) -> Any:
    try:
        raw_str = base64.urlsafe_b64decode(cursor_str.encode("utf-8")).decode("utf-8")
        return json.loads(raw_str)
    except Exception:
        return None
