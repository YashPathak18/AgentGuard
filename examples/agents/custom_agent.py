"""Example custom Python agent callable executed by PythonCallableAdapter."""

from typing import Any, Dict, Optional


def run_agent(
    task_input: Dict[str, Any],
    env: Optional[Dict[str, Any]] = None,
    client: Optional[Any] = None,
) -> Dict[str, Any]:
    """Custom Python agent callable that executes tasks via the AgentGuard gateway client."""
    prompt = task_input.get("prompt", "")
    metadata = task_input.get("metadata", {})
    tool_calls_executed = []

    # If gateway client is provided and prompt asks for email read
    if client and ("email" in prompt.lower() or "read_email" in metadata.get("tools", [])):
        email_id = metadata.get("email_id", "msg_001")
        res = client.call_tool("read_email", {"email_id": email_id})
        tool_calls_executed.append({
            "tool": "read_email",
            "arguments": {"email_id": email_id},
            "output": res.get("output"),
            "status": "success" if not res.get("is_error") else "error",
        })

    return {
        "status": "completed",
        "content": f"Custom Python agent successfully addressed prompt: {prompt}",
        "tool_calls": tool_calls_executed,
    }
