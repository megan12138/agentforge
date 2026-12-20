"""Temporary check for step 1.2: run the tool loop on a task_01 workspace.

Usage: uv run python scripts/smoke_tool_loop.py
"""

import json
from collections import Counter
from pathlib import Path

from agentforge import workspace
from agentforge.harness import Budget, Trace, run_tool_loop

REQUIRED_EVENTS = {"llm_call", "tool_call", "tool_result"}


def next_run_dir(task_id: str, mode: str) -> Path:
    n = 1
    while (workspace.REPO_ROOT / "runs" / f"{task_id}-{mode}-{n}").exists():
        n += 1
    return workspace.REPO_ROOT / "runs" / f"{task_id}-{mode}-{n}"


def main():
    run_dir = next_run_dir("task_01", "smoke")
    ws = workspace.prepare("task_01", run_dir)
    trace = Trace(run_dir / "trace.jsonl")
    trace.node = "smoke"
    trace.round = 0
    answer = run_tool_loop(
        system="You are a careful engineer. Use the tools to read the code. Do not edit files.",
        user="Find the implementation of the delete endpoint and explain it.",
        tool_names=["list_files", "read_file", "search_code"],
        ws=ws,
        trace=trace,
        budget=Budget(),
        max_steps=15,
    )
    print("=== answer\n" + answer)

    events = [json.loads(line) for line in trace.path.read_text().splitlines()]
    counts = Counter(e["type"] for e in events)
    print(f"=== trace: {trace.path.relative_to(workspace.REPO_ROOT)}")
    for e in events:
        data = e["data"]
        if e["type"] == "llm_call":
            info = f"tokens in={data['input_tokens']} out={data['output_tokens']}"
            info += f" tool_calls={data['tool_calls']}"
        elif e["type"] == "tool_call":
            info = f"{data['name']} {data['arguments']}"
        else:
            info = f"{data.get('name', '')} -> {len(data.get('result', ''))} chars"
        print(f"  #{e['seq']:<3} {e['type']:<12} {info}")
    missing = REQUIRED_EVENTS - counts.keys()
    print("=== event counts:", dict(counts))
    print(
        "MISSING: " + ", ".join(sorted(missing))
        if missing
        else "OK: all required events present"
    )
    raise SystemExit(1 if missing else 0)


if __name__ == "__main__":
    main()
