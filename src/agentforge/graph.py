"""LangGraph orchestration: planner -> coder -> tester -> [browser_verify] -> evaluator."""

import json
from pathlib import Path
from typing import TypedDict

from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, Field

from agentforge import browser, llm, tools, workspace
from agentforge.harness import Budget, BudgetExceeded, Trace, run_tool_loop

MAX_REVISIONS = 2  # rounds are 0..MAX_REVISIONS, i.e. at most 3 rounds
CODER_MAX_STEPS = 15
PLANNER_ATTEMPTS = 3  # first try + 2 retries when the plan is not valid JSON

PLANNER_SYSTEM = """\
You plan bug fixes for a small Flask + JavaScript todo app. You do not write code.
Return: a one-sentence summary, the files most likely involved, concrete steps,
and ui_checks. Add a ui_check only when the issue concerns something a user sees
or does in the browser; each check needs a concrete, observable success criterion.
Never plan to modify, add or delete tests; plan changes to source files only.
Give at most 3 ui_checks. Each must start from the app's initial page and data and
be decidable within a few actions; do not assume todos the issue does not mention.
If feedback from a previous round is given, change the plan to address every item
in it; do not repeat an approach that already failed."""

CODER_SYSTEM = """\
You fix bugs in the workspace using the provided tools. Read before you edit.
Make the smallest change that fixes the issue, in source files only.
Never modify tests. When finished, reply with a short summary of what you
changed and why, without calling any tool."""

CODER_TOOLS = ["list_files", "read_file", "search_code", "edit_file", "create_file"]


class ForgeState(TypedDict, total=False):
    task_id: str
    issue: str
    browser: bool  # --browser flag
    round: int
    plan: dict  # {"summary", "files", "steps", "ui_checks": [{"goal", "criteria"}]}
    coder_summary: str
    test_result: dict  # {"passed", "summary", "failures": [...]}
    ui_results: list[
        dict
    ]  # [{"goal", "status": "passed|failed|not_run", "evidence", "screenshots"}]
    feedback: list[str]
    status: str  # running | passed | failed
    fail_reason: str | None


class PlannerFailed(Exception):
    """The planner returned an invalid plan on every attempt."""


class UICheck(BaseModel):
    goal: str = Field(description="What the user should be able to do or see.")
    criteria: str = Field(
        description="Concrete, observable success criterion in the browser."
    )


class Plan(BaseModel):
    summary: str = Field(description="One-sentence summary of the fix.")
    files: list[str] = Field(description="Files most likely involved, relative paths.")
    steps: list[str] = Field(description="Concrete steps for the coder.")
    ui_checks: list[UICheck] = Field(
        default_factory=list,
        description="Browser checks; only when the issue is about something visible in the UI.",
    )


# ---------- pure functions (unit-tested) ----------


def route_after_tester(state: ForgeState) -> str:
    tests_passed = state.get("test_result", {}).get("passed", False)
    has_ui_checks = bool(state.get("plan", {}).get("ui_checks"))
    if tests_passed and state.get("browser") and has_ui_checks:
        return "browser_verify"
    return "evaluator"


def evaluate(state: ForgeState, max_revisions: int = MAX_REVISIONS) -> dict:
    """Evaluator rules from section 3.9. Returns the state update."""
    test_result = state.get("test_result", {})
    ui_results = state.get("ui_results") or [
        {"goal": c["goal"], "status": "not_run", "evidence": "", "screenshots": []}
        for c in state.get("plan", {}).get("ui_checks", [])
    ]
    criteria = {
        c["goal"]: c["criteria"] for c in state.get("plan", {}).get("ui_checks", [])
    }

    ui_ok = all(r["status"] != "failed" for r in ui_results)
    passed = bool(test_result.get("passed")) and ui_ok

    feedback = list(test_result.get("failures", []))
    for r in ui_results:
        if r["status"] == "failed":
            feedback.append(
                f"UI check failed: {criteria.get(r['goal'], r['goal'])} "
                f"-- evidence: {r.get('evidence', '')}"
            )

    update = {"ui_results": ui_results, "feedback": feedback}
    current_round = state.get("round", 0)
    if passed:
        update.update(status="passed", fail_reason=None)
    elif current_round < max_revisions:
        update.update(status="running", round=current_round + 1)
    else:
        reason = "ui_checks_failed" if test_result.get("passed") else "tests_failed"
        update.update(status="failed", fail_reason=reason)
    return update


def route_after_evaluator(state: ForgeState) -> str:
    return "planner" if state.get("status") == "running" else "end"


# ---------- prompts ----------


def _feedback_block(state: ForgeState) -> str:
    feedback = state.get("feedback") or []
    if not feedback:
        return ""
    items = "\n".join(f"- {item}" for item in feedback)
    return f"\n\nFeedback from the previous round (address every item):\n{items}"


def planner_prompt(state: ForgeState, files: str) -> str:
    return (
        f"Issue:\n{state['issue']}\n\nFiles in the workspace:\n{files}"
        + _feedback_block(state)
    )


def coder_prompt(state: ForgeState) -> str:
    plan = json.dumps(state.get("plan", {}), indent=2)
    return f"Issue:\n{state['issue']}\n\nPlan:\n{plan}" + _feedback_block(state)


# ---------- graph ----------


def build_graph(ws: Path, trace: Trace, budget: Budget):
    """Build the compiled graph. ws, trace and budget are bound here, not kept in state."""

    def planner(state: ForgeState) -> dict:
        files = tools.list_files(ws, tools.ListFilesArgs())
        messages = [
            {"role": "system", "content": PLANNER_SYSTEM},
            {"role": "user", "content": planner_prompt(state, files)},
        ]
        for attempt in range(1, PLANNER_ATTEMPTS + 1):
            budget.count_llm_call()
            try:
                plan, usage = llm.structured(messages, Plan)
            except llm.StructuredOutputError as exc:
                usage = exc.usage
                trace.log(
                    "llm_call",
                    {
                        "attempt": attempt,
                        "input_tokens": usage.input_tokens,
                        "output_tokens": usage.output_tokens,
                        "error": str(exc)[:500],
                    },
                )
                continue
            trace.log(
                "llm_call",
                {
                    "attempt": attempt,
                    "input_tokens": usage.input_tokens,
                    "output_tokens": usage.output_tokens,
                },
            )
            return {"plan": plan.model_dump(), "ui_results": []}
        raise PlannerFailed(f"no valid plan after {PLANNER_ATTEMPTS} attempts")

    def coder(state: ForgeState) -> dict:
        summary = run_tool_loop(
            system=CODER_SYSTEM,
            user=coder_prompt(state),
            tool_names=CODER_TOOLS,
            ws=ws,
            trace=trace,
            budget=budget,
            max_steps=CODER_MAX_STEPS,
        )
        return {"coder_summary": summary}

    def tester(state: ForgeState) -> dict:
        return {"test_result": workspace.run_tests(ws)}

    def browser_verify(state: ForgeState) -> dict:
        # One fresh app process and browser page per ui_check (see browser.run_ui_check).
        run_dir = ws.parent
        results = []
        for i, check in enumerate(state.get("plan", {}).get("ui_checks", []), start=1):
            shots_dir = (
                run_dir / "screenshots" / f"round{state.get('round', 0)}_check{i}"
            )
            try:
                result = browser.run_ui_check(
                    ws, check, shots_dir, trace, budget, shots_root=run_dir
                )
            except BudgetExceeded:
                raise
            except Exception as exc:  # noqa: BLE001 - e.g. the app no longer starts
                result = {
                    "goal": check["goal"],
                    "status": "failed",
                    "evidence": f"verifier error: {exc}",
                    "screenshots": [],
                }
            results.append(result)
        return {"ui_results": results}

    def evaluator(state: ForgeState) -> dict:
        return evaluate(state)

    def traced(name, fn):
        def node(state: ForgeState) -> dict:
            budget.check()
            trace.node = name
            trace.round = state.get("round", 0)
            trace.log("node_start")
            update = fn(state)
            trace.log("node_end", update)
            return update

        return node

    def traced_route(name, fn):
        def route(state: ForgeState) -> str:
            target = fn(state)
            trace.log("route", {"from": name, "to": target})
            return target

        return route

    graph = StateGraph(ForgeState)
    for name, fn in [
        ("planner", planner),
        ("coder", coder),
        ("tester", tester),
        ("browser_verify", browser_verify),
        ("evaluator", evaluator),
    ]:
        graph.add_node(name, traced(name, fn))
    graph.add_edge(START, "planner")
    graph.add_edge("planner", "coder")
    graph.add_edge("coder", "tester")
    graph.add_conditional_edges(
        "tester",
        traced_route("tester", route_after_tester),
        {"browser_verify": "browser_verify", "evaluator": "evaluator"},
    )
    graph.add_edge("browser_verify", "evaluator")
    graph.add_conditional_edges(
        "evaluator",
        traced_route("evaluator", route_after_evaluator),
        {"planner": "planner", "end": END},
    )
    return graph.compile()
