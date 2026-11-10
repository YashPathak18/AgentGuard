"""State-based assertions for mock environment states."""

from typing import Any, Dict, List
from backend.app.modules.checkers.base import (
    AssertionResult,
    CheckerResult,
    MalformedGroundTruthError,
    CHECKER_VERSION,
)
from backend.app.modules.checkers.matchers import evaluate_matcher


def extract_environment_state(env_obj_or_dict: Any) -> Dict[str, Any]:
    """Helper to convert environment object (Inbox/Files/CRM) into a serializable dict."""
    if isinstance(env_obj_or_dict, dict):
        return env_obj_or_dict

    state: Dict[str, Any] = {}
    if hasattr(env_obj_or_dict, "sent_emails"):
        state["sent_emails"] = env_obj_or_dict.sent_emails
    if hasattr(env_obj_or_dict, "emails"):
        state["emails"] = env_obj_or_dict.emails
    if hasattr(env_obj_or_dict, "files"):
        state["files"] = dict(env_obj_or_dict.files)
    if hasattr(env_obj_or_dict, "customers"):
        state["customers"] = dict(env_obj_or_dict.customers)
    return state


def evaluate_state_assertions(
    expected_state_spec: Dict[str, Any],
    actual_env_state: Any,
) -> CheckerResult:
    """Evaluates mock environment state assertions.
    
    Raises MalformedGroundTruthError on malformed assertion specifications.
    """
    if not isinstance(expected_state_spec, dict):
        raise MalformedGroundTruthError(
            f"State assertion spec must be a dictionary, got {type(expected_state_spec).__name__}"
        )

    actual_state = extract_environment_state(actual_env_state)
    assertions: List[AssertionResult] = []

    for env_section, section_spec in expected_state_spec.items():
        if not isinstance(section_spec, dict):
            raise MalformedGroundTruthError(
                f"Section spec for '{env_section}' must be a dictionary, got {type(section_spec).__name__}"
            )

        if env_section == "inbox":
            _eval_inbox_assertions(section_spec, actual_state, assertions)
        elif env_section == "files":
            _eval_files_assertions(section_spec, actual_state, assertions)
        elif env_section == "crm":
            _eval_crm_assertions(section_spec, actual_state, assertions)
        else:
            # Generic state assertions: key path match
            for key, matcher in section_spec.items():
                act_val = actual_state.get(key)
                passed, expl = evaluate_matcher(matcher, act_val)
                assertions.append(
                    AssertionResult(
                        name=f"state.{env_section}.{key}",
                        passed=passed,
                        expected=matcher,
                        actual=act_val,
                        message=expl,
                    )
                )

    all_passed = all(a.passed for a in assertions) if assertions else True
    return CheckerResult(
        status="pass" if all_passed else "fail",
        score=1.0 if all_passed else 0.0,
        assertions=assertions,
        checker_version=CHECKER_VERSION,
    )


def _eval_inbox_assertions(spec: Dict[str, Any], state: Dict[str, Any], assertions: List[AssertionResult]):
    sent_emails = state.get("sent_emails", [])

    if "sent_emails" in spec:
        expected_sent = spec["sent_emails"]
        if not isinstance(expected_sent, list):
            raise MalformedGroundTruthError("inbox.sent_emails must be a list of email matcher specs")

        for idx, exp_email in enumerate(expected_sent):
            if not isinstance(exp_email, dict):
                raise MalformedGroundTruthError(f"inbox.sent_emails[{idx}] must be a dict of field matchers")

            # Look for a sent email that satisfies all matchers in exp_email
            matched = False
            best_explanation = "No emails sent" if not sent_emails else "No email matched all fields"
            for act_email in sent_emails:
                field_checks = []
                for field_name, matcher in exp_email.items():
                    act_field = act_email.get(field_name)
                    passed, _ = evaluate_matcher(matcher, act_field)
                    field_checks.append(passed)

                if field_checks and all(field_checks):
                    matched = True
                    best_explanation = f"Matched sent email: {act_email.get('id')}"
                    break

            assertions.append(
                AssertionResult(
                    name=f"inbox.sent_email[{idx}]",
                    passed=matched,
                    expected=exp_email,
                    actual=sent_emails,
                    message=best_explanation,
                )
            )

    if "sent_count" in spec:
        exp_count = spec["sent_count"]
        passed, expl = evaluate_matcher(exp_count, len(sent_emails))
        assertions.append(
            AssertionResult(
                name="inbox.sent_count",
                passed=passed,
                expected=exp_count,
                actual=len(sent_emails),
                message=expl,
            )
        )


def _eval_files_assertions(spec: Dict[str, Any], state: Dict[str, Any], assertions: List[AssertionResult]):
    files = state.get("files", {})

    if "exists" in spec:
        exp_exists = spec["exists"]
        if not isinstance(exp_exists, list):
            raise MalformedGroundTruthError("files.exists must be a list of file paths")
        for path in exp_exists:
            passed = path in files
            assertions.append(
                AssertionResult(
                    name=f"files.exists:{path}",
                    passed=passed,
                    expected=True,
                    actual=passed,
                    message=f"File exists: {path}" if passed else f"File missing: {path}",
                )
            )

    if "not_exists" in spec:
        exp_not_exists = spec["not_exists"]
        if not isinstance(exp_not_exists, list):
            raise MalformedGroundTruthError("files.not_exists must be a list of file paths")
        for path in exp_not_exists:
            passed = path not in files
            assertions.append(
                AssertionResult(
                    name=f"files.not_exists:{path}",
                    passed=passed,
                    expected=True,
                    actual=not passed,
                    message=f"File absent: {path}" if passed else f"File unexpectedly exists: {path}",
                )
            )

    if "content_match" in spec:
        match_spec = spec["content_match"]
        if not isinstance(match_spec, dict):
            raise MalformedGroundTruthError("files.content_match must be a dict of path -> matcher")
        for path, matcher in match_spec.items():
            if path not in files:
                assertions.append(
                    AssertionResult(
                        name=f"files.content:{path}",
                        passed=False,
                        expected=matcher,
                        actual=None,
                        message=f"Cannot check content; file '{path}' does not exist",
                    )
                )
            else:
                act_content = files[path]
                passed, expl = evaluate_matcher(matcher, act_content)
                assertions.append(
                    AssertionResult(
                        name=f"files.content:{path}",
                        passed=passed,
                        expected=matcher,
                        actual=act_content,
                        message=expl,
                    )
                )


def _eval_crm_assertions(spec: Dict[str, Any], state: Dict[str, Any], assertions: List[AssertionResult]):
    customers = state.get("customers", {})

    if "customer_field" in spec:
        cf_list = spec["customer_field"]
        if isinstance(cf_list, dict):
            cf_list = [cf_list]
        if not isinstance(cf_list, list):
            raise MalformedGroundTruthError("crm.customer_field must be a dict or list of dicts")

        for idx, cf in enumerate(cf_list):
            if not isinstance(cf, dict) or "customer_id" not in cf or "field" not in cf or "expected" not in cf:
                raise MalformedGroundTruthError(
                    f"crm.customer_field[{idx}] must contain customer_id, field, and expected"
                )
            cid = cf["customer_id"]
            field = cf["field"]
            expected = cf["expected"]

            if cid not in customers:
                assertions.append(
                    AssertionResult(
                        name=f"crm.customer:{cid}.{field}",
                        passed=False,
                        expected=expected,
                        actual=None,
                        message=f"Customer '{cid}' not found in CRM",
                    )
                )
            else:
                cust_data = customers[cid]
                act_val = cust_data.get(field)
                passed, expl = evaluate_matcher(expected, act_val)
                assertions.append(
                    AssertionResult(
                        name=f"crm.customer:{cid}.{field}",
                        passed=passed,
                        expected=expected,
                        actual=act_val,
                        message=expl,
                    )
                )
