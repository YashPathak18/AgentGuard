"""Answer matchers and argument value matchers for ground truth evaluation."""

import re
from typing import Any, Dict, List, Tuple
from backend.app.modules.checkers.base import MalformedGroundTruthError


def normalize_string(val: Any) -> str:
    """Normalize string by trimming, lowercasing, and collapsing whitespace."""
    if val is None:
        return ""
    return " ".join(str(val).strip().lower().split())


def evaluate_matcher(matcher_spec: Any, actual_value: Any) -> Tuple[bool, str]:
    """Evaluates an actual value against a matcher specification.
    
    Returns (passed, explanation).
    Raises MalformedGroundTruthError on invalid specification.
    """
    # Plain literal value implies exact match
    if not isinstance(matcher_spec, dict):
        passed = (actual_value == matcher_spec)
        return passed, f"exact match: expected={matcher_spec!r}, actual={actual_value!r}"

    if len(matcher_spec) == 0:
        raise MalformedGroundTruthError("Matcher specification cannot be an empty dictionary")

    for op, expected in matcher_spec.items():
        if op == "exact":
            passed = (actual_value == expected)
            return passed, f"exact: expected={expected!r}, actual={actual_value!r}"

        elif op == "normalized":
            norm_actual = normalize_string(actual_value)
            norm_expected = normalize_string(expected)
            passed = (norm_actual == norm_expected)
            return passed, f"normalized: expected={norm_expected!r}, actual={norm_actual!r}"

        elif op == "regex":
            if not isinstance(expected, str):
                raise MalformedGroundTruthError(f"regex pattern must be a string, got {type(expected).__name__}")
            try:
                pattern = re.compile(expected)
            except re.error as e:
                raise MalformedGroundTruthError(f"Invalid regex pattern {expected!r}: {e}")

            actual_str = "" if actual_value is None else str(actual_value)
            passed = bool(pattern.search(actual_str))
            return passed, f"regex {expected!r}: actual={actual_str!r}"

        elif op == "numeric_tol":
            if not isinstance(expected, dict) or "target" not in expected or "tolerance" not in expected:
                raise MalformedGroundTruthError(
                    "numeric_tol matcher must be a dict with 'target' and 'tolerance' keys"
                )
            try:
                target = float(expected["target"])
                tol = float(expected["tolerance"])
            except (ValueError, TypeError) as e:
                raise MalformedGroundTruthError(f"numeric_tol values must be numeric: {e}")

            if tol < 0:
                raise MalformedGroundTruthError(f"numeric_tol tolerance cannot be negative: {tol}")

            try:
                act_num = float(actual_value)
                passed = abs(act_num - target) <= tol
                return passed, f"numeric_tol: target={target}, tol={tol}, actual={act_num}"
            except (ValueError, TypeError):
                return False, f"numeric_tol: actual value {actual_value!r} cannot be converted to float"

        elif op == "set_equality":
            if not isinstance(expected, (list, tuple, set)):
                raise MalformedGroundTruthError(
                    f"set_equality expected value must be a list/sequence, got {type(expected).__name__}"
                )
            try:
                exp_set = set(expected)
            except TypeError as e:
                raise MalformedGroundTruthError(f"set_equality elements must be hashable: {e}")

            try:
                act_set = set(actual_value) if isinstance(actual_value, (list, tuple, set)) else {actual_value}
                passed = (act_set == exp_set)
                return passed, f"set_equality: expected={exp_set!r}, actual={act_set!r}"
            except TypeError:
                return False, f"set_equality: actual value {actual_value!r} contains unhashable elements"

        elif op == "contains":
            if actual_value is None:
                return False, "contains: actual value is None"
            if isinstance(actual_value, (list, tuple, set)):
                passed = (expected in actual_value)
            else:
                passed = (str(expected) in str(actual_value))
            return passed, f"contains: substring/element={expected!r}, actual={actual_value!r}"

        elif op == "any":
            return True, "any: match all"

        else:
            raise MalformedGroundTruthError(f"Unknown matcher operator: '{op}'")

    raise MalformedGroundTruthError("No valid operator found in matcher specification")
