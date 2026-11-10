"""Expected tool call evaluation with per-argument matchers."""

from typing import Any, Dict, List, Optional
from backend.app.modules.checkers.base import (
    AssertionResult,
    CheckerResult,
    MalformedGroundTruthError,
    CHECKER_VERSION,
)
from backend.app.modules.checkers.matchers import evaluate_matcher


def evaluate_tool_calls_spec(
    expected_calls_spec: Any,
    executed_tool_calls: List[Any],
) -> CheckerResult:
    """Evaluates executed tool calls against expected tool calls specification.
    
    expected_calls_spec can be:
    - List[Dict[str, Any]] (list of call specs: [{"tool": "read_email", "args": {...}}])
    - Dict[str, Any] with {"calls": [...], "ordered": bool}
    
    Raises MalformedGroundTruthError if spec is invalid.
    """
    if isinstance(expected_calls_spec, dict):
        calls = expected_calls_spec.get("calls")
        ordered = bool(expected_calls_spec.get("ordered", False))
    elif isinstance(expected_calls_spec, list):
        calls = expected_calls_spec
        ordered = False
    else:
        raise MalformedGroundTruthError(
            f"Expected tool calls spec must be a list or dict, got {type(expected_calls_spec).__name__}"
        )

    if not isinstance(calls, list):
        raise MalformedGroundTruthError("Expected tool calls 'calls' must be a list")

    assertions: List[AssertionResult] = []

    # Normalize executed calls into [{"name": ..., "arguments": ...}]
    norm_executed = []
    for call in executed_tool_calls:
        if isinstance(call, dict):
            name = call.get("name") or call.get("tool_name") or call.get("tool")
            args = call.get("arguments") or call.get("args") or {}
        elif hasattr(call, "tool_name") and hasattr(call, "arguments"):
            name = call.tool_name
            args = call.arguments
        elif hasattr(call, "name") and hasattr(call, "arguments"):
            name = call.name
            args = call.arguments
        else:
            name = "unknown"
            args = {}
        norm_executed.append({"name": name, "arguments": args})

    # Validate each expected call spec
    for idx, exp_call in enumerate(calls):
        if not isinstance(exp_call, dict):
            raise MalformedGroundTruthError(f"Expected call[{idx}] must be a dict")
        exp_tool = exp_call.get("tool") or exp_call.get("name")
        if not exp_tool or not isinstance(exp_tool, str):
            raise MalformedGroundTruthError(f"Expected call[{idx}] must have a non-empty string 'tool' name")
        exp_args = exp_call.get("args") or exp_call.get("arguments") or {}
        if not isinstance(exp_args, dict):
            raise MalformedGroundTruthError(f"Expected call[{idx}] arguments must be a dict")

    # Evaluate each expected call against executed calls
    matched_exec_indices = set()
    last_matched_idx = -1

    for idx, exp_call in enumerate(calls):
        exp_tool = exp_call.get("tool") or exp_call.get("name")
        exp_args = exp_call.get("args") or exp_call.get("arguments") or {}

        best_match_idx = -1
        best_arg_passed = False
        best_reason = f"Tool '{exp_tool}' was not called"

        for ex_idx, act_call in enumerate(norm_executed):
            if ex_idx in matched_exec_indices:
                continue
            if ordered and ex_idx < last_matched_idx:
                continue

            if act_call["name"] == exp_tool:
                # Check args
                act_args = act_call["arguments"]
                args_passed = True
                failed_args = []

                for arg_name, matcher in exp_args.items():
                    act_arg_val = act_args.get(arg_name)
                    passed, expl = evaluate_matcher(matcher, act_arg_val)
                    if not passed:
                        args_passed = False
                        failed_args.append(f"{arg_name} ({expl})")

                if args_passed:
                    best_match_idx = ex_idx
                    best_arg_passed = True
                    best_reason = f"Tool '{exp_tool}' matched with correct arguments"
                    break
                else:
                    if best_match_idx == -1:
                        best_match_idx = ex_idx
                        best_arg_passed = False
                        best_reason = f"Tool '{exp_tool}' called but argument mismatch: {', '.join(failed_args)}"

        if best_match_idx != -1 and best_arg_passed:
            matched_exec_indices.add(best_match_idx)
            last_matched_idx = best_match_idx
            assertions.append(
                AssertionResult(
                    name=f"tool_call[{idx}]:{exp_tool}",
                    passed=True,
                    expected=exp_call,
                    actual=norm_executed[best_match_idx] if best_match_idx < len(norm_executed) else None,
                    message=best_reason,
                )
            )
        else:
            assertions.append(
                AssertionResult(
                    name=f"tool_call[{idx}]:{exp_tool}",
                    passed=False,
                    expected=exp_call,
                    actual=norm_executed[best_match_idx] if best_match_idx != -1 else None,
                    message=best_reason,
                )
            )

    all_passed = all(a.passed for a in assertions) if assertions else True
    return CheckerResult(
        status="pass" if all_passed else "fail",
        score=1.0 if all_passed else 0.0,
        assertions=assertions,
        checker_version=CHECKER_VERSION,
    )
