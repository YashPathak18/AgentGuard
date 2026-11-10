"""Subprocess Host for Python Callable Agents.

NOTE: This subprocess environment provides execution isolation for stability
and reliability (containing agent crashes, memory growth, or hangs).
It is NOT an impenetrable security sandbox.
"""

import asyncio
import importlib
import inspect
import json
import os
import sys
import traceback

from backend.app.sdk.client import AgentGuardClient


def main():
    try:
        raw_input = sys.stdin.read()
        if not raw_input.strip():
            print(json.dumps({"status": "failed", "error": "Empty input received on stdin"}))
            sys.exit(1)

        payload = json.loads(raw_input)
        entrypoint = payload.get("entrypoint", "")
        task_input = payload.get("input", {})
        task_env = payload.get("env", {})

        if ":" not in entrypoint:
            print(
                json.dumps({
                    "status": "failed",
                    "error": f"Invalid entrypoint format '{entrypoint}', expected 'module:function'",
                })
            )
            sys.exit(1)

        module_name, func_name = entrypoint.split(":", 1)

        # Ensure cwd and parent directory are on sys.path
        if os.getcwd() not in sys.path:
            sys.path.insert(0, os.getcwd())

        module = importlib.import_module(module_name)
        func = getattr(module, func_name, None)

        if not func:
            print(
                json.dumps({
                    "status": "failed",
                    "error": f"Function '{func_name}' not found in module '{module_name}'",
                })
            )
            sys.exit(1)

        client = AgentGuardClient(task_id=task_input.get("task_id", ""))

        # Invoke callable (supporting both sync and async functions)
        sig = inspect.signature(func)
        param_count = len(sig.parameters)

        if inspect.iscoroutinefunction(func):
            if param_count == 1:
                res = asyncio.run(func(task_input))
            elif param_count == 2:
                res = asyncio.run(func(task_input, task_env))
            else:
                res = asyncio.run(func(task_input, task_env, client))
        else:
            if param_count == 1:
                res = func(task_input)
            elif param_count == 2:
                res = func(task_input, task_env)
            else:
                res = func(task_input, task_env, client)

        if isinstance(res, dict):
            output = {
                "status": res.get("status", "completed"),
                "content": res.get("content", str(res)),
                "tool_calls": res.get("tool_calls", []),
                "error": res.get("error"),
            }
        else:
            output = {
                "status": "completed",
                "content": str(res) if res is not None else None,
                "tool_calls": [],
                "error": None,
            }

        print(json.dumps(output))
        sys.exit(0)

    except Exception as exc:
        err_msg = "".join(traceback.format_exception(type(exc), exc, exc.__traceback__))
        print(
            json.dumps({
                "status": "failed",
                "error": str(exc),
                "traceback": err_msg,
                "content": None,
                "tool_calls": [],
            })
        )
        sys.exit(1)


if __name__ == "__main__":
    main()
