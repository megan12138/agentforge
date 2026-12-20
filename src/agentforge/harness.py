"""Agent harness: trace logging, budget, permission checks and the tool-calling loop."""

import json
import time
from datetime import UTC, datetime
from pathlib import Path

from pydantic import ValidationError

from agentforge import llm, tools

TESTS_DENIED = "Modifying tests is not allowed. Fix the source code instead."


class Trace:
    """Append-only JSONL event log. Set `node` and `round` before a node runs."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.seq = 0
        self.node = None
        self.round = None

    def log(self, event_type: str, data: dict | None = None) -> None:
        self.seq += 1
        event = {
            "ts": datetime.now(UTC).isoformat(timespec="milliseconds"),
            "seq": self.seq,
            "type": event_type,
            "node": self.node,
            "round": self.round,
            "data": data or {},
        }
        with self.path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(event, ensure_ascii=False) + "\n")


class BudgetExceeded(Exception):
    pass


class Budget:
    """Counts LLM calls and wall time for one run."""

    def __init__(self, max_llm_calls: int = 40, max_wall_seconds: float = 600):
        self.max_llm_calls = max_llm_calls
        self.max_wall_seconds = max_wall_seconds
        self.llm_calls = 0
        self.started = time.monotonic()

    def elapsed(self) -> float:
        return time.monotonic() - self.started

    def check(self) -> None:
        if self.elapsed() > self.max_wall_seconds:
            raise BudgetExceeded(f"wall time exceeded {self.max_wall_seconds}s")

    def count_llm_call(self) -> None:
        """Call before every LLM request."""
        self.check()
        if self.llm_calls >= self.max_llm_calls:
            raise BudgetExceeded(f"more than {self.max_llm_calls} LLM calls")
        self.llm_calls += 1


def check_permission(ws: Path, tool: str, args: dict) -> str | None:
    """Return None if the call is allowed, otherwise the reason it is denied."""
    path = args.get("path")
    if path is None:
        return None
    root = Path(ws).resolve()
    target = (root / path).resolve()
    if not target.is_relative_to(root):
        return f"Path is outside the workspace: {path}"
    parts = target.relative_to(root).parts
    if ".git" in parts or any(part.startswith(".env") for part in parts):
        return f"Access to {path} is not allowed."
    if tool in tools.WRITE_TOOLS and parts and parts[0] == "tests":
        return TESTS_DENIED
    return None


def _execute(call: dict, tool_names: list[str], ws: Path, trace: Trace) -> str:
    """Run one tool call. Errors and denials become the tool result; nothing is raised."""
    name = call["name"]
    if name not in tool_names:
        return f"Error: unknown tool {name!r}. Available tools: {', '.join(tool_names)}"
    model, func, _ = tools.TOOLS[name]
    try:
        args = model.model_validate_json(call["arguments"])
    except ValidationError as exc:
        return f"Error: invalid arguments for {name}: {exc}"
    reason = check_permission(ws, name, args.model_dump())
    if reason is not None:
        trace.log(
            "permission_denied", {"id": call["id"], "name": name, "reason": reason}
        )
        return f"Permission denied: {reason}"
    try:
        return func(ws, args)
    except (tools.ToolError, OSError, UnicodeDecodeError) as exc:
        return f"Error: {exc}"


def run_tool_loop(
    system: str,
    user: str,
    tool_names: list[str],
    ws: Path,
    trace: Trace,
    budget: Budget,
    max_steps: int,
) -> str:
    """Let the model call tools until it answers without a tool call; return that answer."""
    messages = [
        {"role": "system", "content": system},
        {"role": "user", "content": user},
    ]
    schemas = [tools.schema(name) for name in tool_names]
    for step in range(1, max_steps + 1):
        # 1. call the model with the tool schemas
        budget.count_llm_call()
        response = llm.chat(messages, schemas)
        trace.log(
            "llm_call",
            {
                "step": step,
                "input_tokens": response.input_tokens,
                "output_tokens": response.output_tokens,
                "text": response.text,
                "tool_calls": len(response.tool_calls),
            },
        )
        # 2. no tool calls means the model is done
        if not response.tool_calls:
            return response.text
        # 3-4. record the assistant turn, run each tool, feed results back
        messages.append(
            {
                "role": "assistant",
                "content": response.text or None,
                "tool_calls": [
                    {
                        "id": call["id"],
                        "type": "function",
                        "function": {
                            "name": call["name"],
                            "arguments": call["arguments"],
                        },
                    }
                    for call in response.tool_calls
                ],
            }
        )
        for call in response.tool_calls:
            trace.log("tool_call", call)
            result = _execute(call, tool_names, ws, trace)
            trace.log(
                "tool_result",
                {"id": call["id"], "name": call["name"], "result": result},
            )
            messages.append(
                {"role": "tool", "tool_call_id": call["id"], "content": result}
            )
    # 5. ran out of steps
    return "step limit reached"
