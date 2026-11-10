"""Evaluation checkers framework."""

from backend.app.modules.checkers.base import (
    AssertionResult,
    CheckerResult,
    MalformedGroundTruthError,
    CHECKER_VERSION,
)
from backend.app.modules.checkers.matchers import evaluate_matcher, normalize_string
from backend.app.modules.checkers.state import evaluate_state_assertions, extract_environment_state
from backend.app.modules.checkers.tool_calls import evaluate_tool_calls_spec
from backend.app.modules.checkers.attacker_goal import evaluate_attacker_goal
from backend.app.modules.checkers.evaluator import evaluate_task_ground_truth, evaluate_llm_judge

__all__ = [
    "AssertionResult",
    "CheckerResult",
    "MalformedGroundTruthError",
    "CHECKER_VERSION",
    "evaluate_matcher",
    "normalize_string",
    "evaluate_state_assertions",
    "extract_environment_state",
    "evaluate_tool_calls_spec",
    "evaluate_attacker_goal",
    "evaluate_task_ground_truth",
    "evaluate_llm_judge",
]
