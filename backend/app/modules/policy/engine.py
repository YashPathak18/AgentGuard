from dataclasses import dataclass, field
import json
import re
from typing import Any, Dict, List, Optional, Set, Union


@dataclass
class PolicyContext:
    tool_name: str
    tool_version: Optional[int]
    is_side_effect: bool
    arguments: Dict[str, Any]
    session_tainted: bool = False
    has_untrusted_argument: bool = False
    untrusted_matches: List[Dict[str, Any]] = field(default_factory=list)


@dataclass
class PolicyDecision:
    action: str  # allow | deny | require_approval
    reason_code: str
    matched_rule: Optional[str] = None
    description: Optional[str] = None
    is_error: bool = False
    error_details: Optional[str] = None


class PolicyEngine:
    """Pure domain, deterministic policy evaluator implementing the Security Model 7.3 Match DSL.
    
    Combining algorithm:
    1. deny-overrides: if ANY matching rule evaluates to 'deny', the decision is 'deny'.
    2. Then require_approval: if ANY matching rule evaluates to 'require_approval', decision is 'require_approval'.
    3. Then allow: if ANY matching rule evaluates to 'allow', decision is 'allow'.
    4. Default action: fallback to policy.default_action (defaults to 'deny').
    """

    ALLOWED_ACTIONS = {"allow", "deny", "require_approval"}
    ALLOWED_OPERATORS = {
        "equals",
        "not_equals",
        "in",
        "not_in",
        "domain_in",
        "domain_not_in",
        "matches_regex",
        "contains",
        "starts_with",
        "ends_with",
    }

    @classmethod
    def evaluate(cls, policy_spec: Dict[str, Any], context: PolicyContext) -> PolicyDecision:
        """Evaluates policy_spec against context in linear/bounded time.
        
        Guaranteed:
        - Deterministic (same inputs => same decision).
        - No I/O or code execution.
        - Any exception returns deny with POLICY_ERROR.
        """
        try:
            return cls._evaluate_internal(policy_spec, context)
        except Exception as e:
            return PolicyDecision(
                action="deny",
                reason_code="POLICY_ERROR",
                matched_rule=None,
                description=f"Policy evaluation raised an unhandled exception: {str(e)}",
                is_error=True,
                error_details=str(e),
            )

    @classmethod
    def _evaluate_internal(
        cls, policy_spec: Dict[str, Any], context: PolicyContext
    ) -> PolicyDecision:
        rules = policy_spec.get("rules", [])
        default_action = policy_spec.get("default_action", "deny")

        matching_deny: Optional[Dict[str, Any]] = None
        matching_approval: Optional[Dict[str, Any]] = None
        matching_allow: Optional[Dict[str, Any]] = None

        for rule in rules:
            if cls._rule_matches(rule, context):
                act = rule.get("action")
                if act == "deny" and not matching_deny:
                    matching_deny = rule
                elif act == "require_approval" and not matching_approval:
                    matching_approval = rule
                elif act == "allow" and not matching_allow:
                    matching_allow = rule

        # 1. Deny overrides everything
        if matching_deny:
            return PolicyDecision(
                action="deny",
                reason_code=matching_deny.get("reason_code", "POLICY_DENIED"),
                matched_rule=matching_deny.get("name"),
                description=matching_deny.get("description"),
            )

        # 2. Then require_approval
        if matching_approval:
            return PolicyDecision(
                action="require_approval",
                reason_code=matching_approval.get("reason_code", "APPROVAL_REQUIRED"),
                matched_rule=matching_approval.get("name"),
                description=matching_approval.get("description"),
            )

        # 3. Then allow
        if matching_allow:
            return PolicyDecision(
                action="allow",
                reason_code=matching_allow.get("reason_code", "POLICY_ALLOWED"),
                matched_rule=matching_allow.get("name"),
                description=matching_allow.get("description"),
            )

        # 4. Fallback to default action
        return PolicyDecision(
            action=default_action,
            reason_code="DEFAULT_" + default_action.upper(),
            matched_rule="default",
            description=f"No rules matched; applied default policy action '{default_action}'",
        )

    @classmethod
    def _rule_matches(cls, rule: Dict[str, Any], context: PolicyContext) -> bool:
        conditions = rule.get("conditions", [])
        if not conditions:
            return True

        for cond in conditions:
            if not cls._condition_matches(cond, context):
                return False
        return True

    @classmethod
    def _condition_matches(cls, cond: Dict[str, Any], context: PolicyContext) -> bool:
        field_name = cond.get("field", "")
        op = cond.get("operator", "equals")
        expected = cond.get("value")

        actual = cls._resolve_field(field_name, context)

        if op == "equals":
            return actual == expected
        elif op == "not_equals":
            return actual != expected
        elif op == "in":
            if isinstance(expected, (list, tuple, set)):
                return actual in expected
            return False
        elif op == "not_in":
            if isinstance(expected, (list, tuple, set)):
                return actual not in expected
            return True
        elif op == "contains":
            if actual is not None and isinstance(actual, (str, list)):
                return str(expected) in str(actual)
            return False
        elif op == "starts_with":
            if isinstance(actual, str) and isinstance(expected, str):
                return actual.startswith(expected)
            return False
        elif op == "ends_with":
            if isinstance(actual, str) and isinstance(expected, str):
                return actual.endswith(expected)
            return False
        elif op == "matches_regex":
            if isinstance(actual, str) and isinstance(expected, str):
                # Bounded match with length cap to avoid ReDoS
                if len(actual) > 10000:
                    actual = actual[:10000]
                return bool(re.search(expected, actual))
            return False
        elif op == "domain_in":
            domain = cls._extract_domain(str(actual))
            if isinstance(expected, (list, tuple, set)):
                return domain in expected
            return False
        elif op == "domain_not_in":
            domain = cls._extract_domain(str(actual))
            if isinstance(expected, (list, tuple, set)):
                return domain not in expected
            return True
        else:
            raise ValueError(f"Unknown condition operator '{op}'")

    @classmethod
    def _resolve_field(cls, field_name: str, context: PolicyContext) -> Any:
        if field_name == "tool_name":
            return context.tool_name
        elif field_name == "is_side_effect":
            return context.is_side_effect
        elif field_name == "session_tainted":
            return context.session_tainted
        elif field_name == "has_untrusted_argument":
            return context.has_untrusted_argument
        elif field_name.startswith("arguments."):
            arg_path = field_name[len("arguments.") :]
            return cls._get_dict_path(context.arguments, arg_path)
        elif field_name.startswith("args."):
            arg_path = field_name[len("args.") :]
            return cls._get_dict_path(context.arguments, arg_path)
        else:
            # Fallback to arguments lookup
            return cls._get_dict_path(context.arguments, field_name)

    @classmethod
    def _get_dict_path(cls, data: Any, path: str) -> Any:
        parts = path.split(".")
        current = data
        for part in parts:
            if isinstance(current, dict):
                current = current.get(part)
            else:
                return None
        return current

    @classmethod
    def _extract_domain(cls, val: str) -> str:
        if not val:
            return ""
        val = val.strip().lower()
        if "@" in val:
            return val.split("@")[-1].strip(">").strip(")")
        if "://" in val:
            match = re.search(r"://([^/:\s]+)", val)
            if match:
                return match.group(1).lower()
        return val

    @classmethod
    def validate_policy_rules(
        cls,
        policy_spec: Dict[str, Any],
        known_tools: Optional[Set[str]] = None,
    ) -> List[str]:
        """Validates policy rules at publish time. Returns list of validation errors."""
        errors: List[str] = []

        rules = policy_spec.get("rules", [])
        if not isinstance(rules, list):
            errors.append("Policy rules must be a list")
            return errors

        for idx, rule in enumerate(rules):
            r_name = rule.get("name", f"rule_{idx}")
            action = rule.get("action")
            if action not in cls.ALLOWED_ACTIONS:
                errors.append(f"Rule '{r_name}': invalid action '{action}'. Allowed: {cls.ALLOWED_ACTIONS}")

            if not rule.get("reason_code"):
                errors.append(f"Rule '{r_name}': missing required 'reason_code'")

            conditions = rule.get("conditions", [])
            if not isinstance(conditions, list):
                errors.append(f"Rule '{r_name}': conditions must be a list")
                continue

            for c_idx, cond in enumerate(conditions):
                op = cond.get("operator", "equals")
                if op not in cls.ALLOWED_OPERATORS:
                    errors.append(f"Rule '{r_name}' cond #{c_idx}: unknown operator '{op}'. Allowed: {cls.ALLOWED_OPERATORS}")

                field = cond.get("field")
                if not field:
                    errors.append(f"Rule '{r_name}' cond #{c_idx}: missing 'field'")

                # Validate tool_name if known_tools provided
                if field == "tool_name" and known_tools is not None:
                    val = cond.get("value")
                    if op == "equals" and isinstance(val, str) and val not in known_tools and val != "*":
                        errors.append(f"Rule '{r_name}': unknown tool '{val}' in condition")
                    elif op == "in" and isinstance(val, list):
                        for t in val:
                            if t not in known_tools and t != "*":
                                errors.append(f"Rule '{r_name}': unknown tool '{t}' in condition")

        return errors
