"""Command-line entry point: `agentforge run`, `agentforge eval` and `agentforge verify`."""

import json
import os
from pathlib import Path
from typing import Annotated

import typer
from dotenv import load_dotenv

from agentforge import browser as cua
from agentforge import evaluate, report, workspace
from agentforge.graph import PlannerFailed, build_graph
from agentforge.harness import Budget, BudgetExceeded, Trace

app = typer.Typer(add_completion=False, no_args_is_help=True)

RUNS_DIR = workspace.REPO_ROOT / "runs"


@app.callback()
def main() -> None:
    """AgentForge: multi-agent bug fixing on a small target app."""


def next_run_dir(runs_root: Path, task_id: str, mode: str) -> Path:
    n = 1
    while (runs_root / f"{task_id}-{mode}-{n}").exists():
        n += 1
    return runs_root / f"{task_id}-{mode}-{n}"


def run_task(
    task_id: str, browser: bool, runs_root: Path = RUNS_DIR
) -> tuple[Path, dict]:
    """Run the full graph on one task, write patch.diff and report.md.

    Returns (run_dir, summary) where summary is the run_end event data.
    """
    issue_path = workspace.TASKS_DIR / task_id / "issue.md"
    if not issue_path.is_file():
        raise typer.BadParameter(f"unknown task: {task_id}")
    issue = issue_path.read_text(encoding="utf-8")

    run_dir = next_run_dir(runs_root, task_id, "browser" if browser else "baseline")
    ws = workspace.prepare(task_id, run_dir)
    trace = Trace(run_dir / "trace.jsonl")
    budget = Budget()
    trace.log(
        "run_start", {"task_id": task_id, "browser": browser, "run_dir": run_dir.name}
    )
    typer.echo(f"run {run_dir.name}")

    state = {
        "task_id": task_id,
        "issue": issue,
        "browser": browser,
        "round": 0,
        "feedback": [],
        "status": "running",
        "fail_reason": None,
    }
    graph = build_graph(ws, trace, budget)
    error_detail = None
    try:
        for values in graph.stream(
            state, {"recursion_limit": 50}, stream_mode="values"
        ):
            state = values
    except BudgetExceeded as exc:
        state = {**state, "status": "failed", "fail_reason": "budget_exhausted"}
        error_detail = str(exc)
    except PlannerFailed as exc:
        state = {**state, "status": "failed", "fail_reason": "planner_invalid_output"}
        error_detail = str(exc)

    (run_dir / "patch.diff").write_text(workspace.diff(ws), encoding="utf-8")
    summary = {
        "status": state.get("status"),
        "fail_reason": state.get("fail_reason"),
        "rounds": state.get("round", 0) + 1,
        "llm_calls": budget.llm_calls,
        "seconds": round(budget.elapsed(), 1),
    }
    if error_detail:
        summary["error"] = error_detail
    trace.node = None
    trace.log("run_end", summary)
    report.write_report(run_dir, issue)
    return run_dir, summary


@app.command()
def run(
    task_id: str,
    browser: bool = typer.Option(
        False, "--browser", help="Verify UI checks in a browser."
    ),
) -> None:
    """Run the full graph on one task."""
    run_dir, summary = run_task(task_id, browser)
    typer.echo(json.dumps(summary))
    typer.echo(f"report: {(run_dir / 'report.md').relative_to(workspace.REPO_ROOT)}")


@app.command("eval")
def eval_command(
    repeats: int = typer.Option(2, "--repeats", min=1, help="Runs per task."),
    browser: bool = typer.Option(
        False, "--browser", help="Verify UI checks in a browser."
    ),
) -> None:
    """Run every task several times, judge each run with the hidden checks."""
    load_dotenv()
    model = os.environ.get("LLM_MODEL", "unknown")
    path = evaluate.run_eval(repeats, browser, run_task, model)
    typer.echo(path.read_text(encoding="utf-8"))
    typer.echo(f"summary: {path.relative_to(workspace.REPO_ROOT)}")


@app.command()
def verify(
    app_dir: Annotated[
        Path, typer.Option("--app", help="Directory containing app.py.")
    ],
    goal: Annotated[
        str, typer.Option("--goal", help="What the user should be able to do.")
    ],
    criteria: Annotated[
        str, typer.Option("--criteria", help="Observable success criterion.")
    ],
) -> None:
    """Debug command: verify one UI check in a browser, outside the graph."""
    if not (app_dir / "app.py").is_file():
        raise typer.BadParameter(f"no app.py in {app_dir}")
    n = 1
    while (RUNS_DIR / f"verify-{n}").exists():
        n += 1
    run_dir = RUNS_DIR / f"verify-{n}"
    trace = Trace(run_dir / "trace.jsonl")
    trace.node = "browser_verify"
    trace.round = 0
    budget = Budget()
    check = {"goal": goal, "criteria": criteria}
    result = cua.run_ui_check(
        app_dir.resolve(),
        check,
        run_dir / "screenshots",
        trace,
        budget,
        shots_root=run_dir,
    )
    typer.echo(json.dumps(result, indent=2, ensure_ascii=False))
    typer.echo(f"llm calls: {budget.llm_calls}, seconds: {round(budget.elapsed(), 1)}")
    typer.echo(f"run dir: {run_dir.relative_to(workspace.REPO_ROOT)}")
