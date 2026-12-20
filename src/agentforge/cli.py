"""Command-line entry point: `agentforge run <task_id> [--browser]`."""

import json
from pathlib import Path

import typer

from agentforge import workspace
from agentforge.graph import build_graph
from agentforge.harness import Budget, BudgetExceeded, Trace

app = typer.Typer(add_completion=False, no_args_is_help=True)


@app.callback()
def main() -> None:
    """AgentForge: multi-agent bug fixing on a small target app."""


def next_run_dir(task_id: str, mode: str) -> Path:
    runs = workspace.REPO_ROOT / "runs"
    n = 1
    while (runs / f"{task_id}-{mode}-{n}").exists():
        n += 1
    return runs / f"{task_id}-{mode}-{n}"


@app.command()
def run(
    task_id: str,
    browser: bool = typer.Option(
        False, "--browser", help="Verify UI checks in a browser."
    ),
) -> None:
    """Run the full graph on one task."""
    issue_path = workspace.TASKS_DIR / task_id / "issue.md"
    if not issue_path.is_file():
        raise typer.BadParameter(f"unknown task: {task_id}")

    run_dir = next_run_dir(task_id, "browser" if browser else "baseline")
    ws = workspace.prepare(task_id, run_dir)
    trace = Trace(run_dir / "trace.jsonl")
    budget = Budget()
    trace.log(
        "run_start", {"task_id": task_id, "browser": browser, "run_dir": run_dir.name}
    )
    typer.echo(f"run {run_dir.name}")

    state = {
        "task_id": task_id,
        "issue": issue_path.read_text(encoding="utf-8"),
        "browser": browser,
        "round": 0,
        "feedback": [],
        "status": "running",
        "fail_reason": None,
    }
    graph = build_graph(ws, trace, budget)
    budget_reason = None
    try:
        for values in graph.stream(
            state, {"recursion_limit": 50}, stream_mode="values"
        ):
            state = values
    except BudgetExceeded as exc:
        state = {**state, "status": "failed", "fail_reason": "budget_exhausted"}
        budget_reason = str(exc)

    (run_dir / "patch.diff").write_text(workspace.diff(ws), encoding="utf-8")
    summary = {
        "status": state.get("status"),
        "fail_reason": state.get("fail_reason"),
        "rounds": state.get("round", 0) + 1,
        "llm_calls": budget.llm_calls,
        "seconds": round(budget.elapsed(), 1),
    }
    if budget_reason:
        summary["budget_reason"] = budget_reason
    trace.node = None
    trace.log("run_end", summary)

    final = {k: v for k, v in state.items() if k != "issue"}
    typer.echo(json.dumps(final, indent=2, ensure_ascii=False))
    typer.echo(json.dumps(summary))
    typer.echo(f"run dir: {run_dir.relative_to(workspace.REPO_ROOT)}")
