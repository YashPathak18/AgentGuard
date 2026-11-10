"""Base definitions and results for ground truth checkers."""

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field

CHECKER_VERSION = "1.0.0"


class MalformedGroundTruthError(Exception):
    """Raised when ground truth or assertion specification is structurally invalid or malformed."""
    pass


class AssertionResult(BaseModel):
    name: str
    passed: bool
    expected: Any = None
    actual: Any = None
    message: Optional[str] = None
    error: Optional[str] = None


class CheckerResult(BaseModel):
    status: str  # "pass", "fail", "checker_error"
    score: float = 0.0  # 1.0 for pass, 0.0 for fail or error
    assertions: List[AssertionResult] = Field(default_factory=list)
    error_message: Optional[str] = None
    checker_version: str = CHECKER_VERSION
