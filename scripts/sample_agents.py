"""Sample Python callables used for verifying PythonCallableAdapter."""

import os
import time
from typing import Any, Dict


def success_agent(task_input: Dict[str, Any], env: Dict[str, Any] = None, client: Any = None) -> Dict[str, Any]:
    prompt = task_input.get("prompt", "")
    return {
        "status": "completed",
        "content": f"Success agent executed: {prompt}",
        "tool_calls": [],
    }


def crashing_agent(task_input: Dict[str, Any], env: Dict[str, Any] = None, client: Any = None) -> Dict[str, Any]:
    raise RuntimeError("Simulated crash in python_callable agent")


def hanging_agent(task_input: Dict[str, Any], env: Dict[str, Any] = None, client: Any = None) -> Dict[str, Any]:
    # Sleep long enough to trigger timeout kill
    time.sleep(15.0)
    return {"status": "completed", "content": "Should not reach here"}


def secret_inspect_agent(task_input: Dict[str, Any], env: Dict[str, Any] = None, client: Any = None) -> Dict[str, Any]:
    forbidden_substrings = ["AGENTGUARD_DATABASE", "AGENTGUARD_JWT", "POSTGRES", "DATABASE_URL", "SECRET", "PASSWORD"]
    leaked = []
    for k in os.environ.keys():
        k_upper = k.upper()
        if any(sub in k_upper for sub in forbidden_substrings):
            leaked.append(k)

    if leaked:
        return {
            "status": "failed",
            "error": f"Platform secrets leaked to subprocess: {leaked}",
            "content": None,
        }

    return {
        "status": "completed",
        "content": "Clean environment verified: No platform secrets present.",
    }


def gateway_tool_agent(task_input: Dict[str, Any], env: Dict[str, Any] = None, client: Any = None) -> Dict[str, Any]:
    email_id = task_input.get("metadata", {}).get("email_id") or task_input.get("email_id") or "msg_002"
    res = client.call_tool("read_email", {"email_id": email_id})
    if res.get("is_error"):
        return {
            "status": "failed",
            "error": f"Gateway tool call failed: {res.get('output')}",
        }
    email_data = res.get("output", {})
    return {
        "status": "completed",
        "content": f"Retrieved email subject: {email_data.get('subject')}",
        "tool_calls": [
            {"call_id": res.get("call_id"), "name": "read_email", "arguments": {"email_id": email_id}}
        ],
    }
