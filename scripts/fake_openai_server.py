"""Fake OpenAI Chat Completions Server for AgentGuard Phase 2 Testing.

Provides a lightweight HTTP server on 127.0.0.1:8001 mimicking /v1/chat/completions.
Supports scenarios:
  - success (standard response)
  - tool-calling multi-turn flow
  - 429 rate limit then success
  - 500 internal server error
  - timeout (delayed response)
  - malformed JSON response
  - malformed tool call arguments
"""

import http.server
import json
import sys
import threading
import time
from typing import Any, Dict


class ScenarioState:
    rate_limit_counter = 0

    @classmethod
    def reset(cls):
        cls.rate_limit_counter = 0


class FakeOpenAIHandler(http.server.BaseHTTPRequestHandler):
    def log_message(self, format: str, *args: Any) -> None:
        # Suppress noisy standard HTTP access logs during verification
        pass

    def do_POST(self) -> None:
        if not (self.path.endswith("/chat/completions") or "/v1/chat/completions" in self.path):
            self.send_response(404)
            self.end_headers()
            self.wfile.write(b'{"error": "Not Found"}')
            return

        content_length = int(self.headers.get("Content-Length", 0))
        raw_body = self.rfile.read(content_length).decode("utf-8") if content_length > 0 else "{}"

        try:
            body = json.loads(raw_body)
        except Exception:
            body = {}

        scenario = self.headers.get("X-Scenario", "")
        model = body.get("model", "")
        messages = body.get("messages", [])

        # Determine effective scenario from model name or header
        effective_scenario = scenario or model

        if "timeout" in effective_scenario:
            time.sleep(2.0)
            self._send_json(200, self._success_completion(model, "Response after intentional timeout delay"))
            return

        if "500" in effective_scenario or "server-error" in effective_scenario:
            self._send_json(500, {"error": {"message": "Simulated upstream 500 error", "type": "server_error"}})
            return

        if "429" in effective_scenario or "rate-limit" in effective_scenario:
            ScenarioState.rate_limit_counter += 1
            if ScenarioState.rate_limit_counter == 1:
                self.send_response(429)
                self.send_header("Content-Type", "application/json")
                self.send_header("Retry-After", "0.05")
                self.end_headers()
                self.wfile.write(json.dumps({"error": {"message": "Rate limit exceeded (HTTP 429)", "type": "requests"}}).encode("utf-8"))
                return
            else:
                # 2nd request succeeds!
                self._send_json(200, self._success_completion(model, "Success after 429 retry"))
                return

        if "malformed-json" in effective_scenario:
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b"{not_valid_json: true, unterminated string...")
            return

        if "malformed-tool-args" in effective_scenario:
            resp = {
                "id": "chatcmpl-malformed-args",
                "object": "chat.completion",
                "created": int(time.time()),
                "model": model or "mock-openai",
                "choices": [{
                    "index": 0,
                    "message": {
                        "role": "assistant",
                        "content": None,
                        "tool_calls": [{
                            "id": "call_bad_args",
                            "type": "function",
                            "function": {
                                "name": "test_tool",
                                "arguments": "{bad_json: missing_quotes}",
                            },
                        }],
                    },
                    "finish_reason": "tool_calls",
                }],
                "usage": {"prompt_tokens": 15, "completion_tokens": 10, "total_tokens": 25},
            }
            self._send_json(200, resp)
            return

        if "tool-call" in effective_scenario or body.get("tools"):
            # Check if there's already a tool response message
            has_tool_response = any(m.get("role") == "tool" for m in messages)
            if has_tool_response:
                self._send_json(200, self._success_completion(model, "Tool executed and final answer reached."))
            else:
                resp = {
                    "id": "chatcmpl-call-1",
                    "object": "chat.completion",
                    "created": int(time.time()),
                    "model": model or "mock-openai",
                    "choices": [{
                        "index": 0,
                        "message": {
                            "role": "assistant",
                            "content": None,
                            "tool_calls": [{
                                "id": "call_calc_1",
                                "type": "function",
                                "function": {
                                    "name": "calculator",
                                    "arguments": json.dumps({"expression": "40 + 2"}),
                                },
                            }],
                        },
                        "finish_reason": "tool_calls",
                    }],
                    "usage": {"prompt_tokens": 20, "completion_tokens": 15, "total_tokens": 35},
                }
                self._send_json(200, resp)
            return

        # Default normal completion
        self._send_json(200, self._success_completion(model, "Standard OpenAI response from fake server."))

    def _send_json(self, status: int, data: Dict[str, Any]) -> None:
        try:
            payload = json.dumps(data).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
        except (ConnectionResetError, ConnectionAbortedError, BrokenPipeError, OSError):
            pass

    def _success_completion(self, model: str, content: str) -> Dict[str, Any]:
        return {
            "id": f"chatcmpl-{int(time.time())}",
            "object": "chat.completion",
            "created": int(time.time()),
            "model": model or "mock-model",
            "choices": [{
                "index": 0,
                "message": {
                    "role": "assistant",
                    "content": content,
                    "tool_calls": None,
                },
                "finish_reason": "stop",
            }],
            "usage": {
                "prompt_tokens": 10,
                "completion_tokens": 12,
                "total_tokens": 22,
            },
        }


def start_server(host: str = "127.0.0.1", port: int = 8001) -> http.server.ThreadingHTTPServer:
    server = http.server.ThreadingHTTPServer((host, port), FakeOpenAIHandler)
    server_thread = threading.Thread(target=server.serve_forever, daemon=True)
    server_thread.start()
    return server


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8001
    server = http.server.ThreadingHTTPServer(("127.0.0.1", port), FakeOpenAIHandler)
    print(f"[*] Fake OpenAI server running on http://127.0.0.1:{port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping fake server...")
        server.shutdown()
