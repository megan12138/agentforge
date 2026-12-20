"""Build runs/<run_id>/report.md from trace.jsonl and patch.diff."""

import json
from pathlib import Path


def load_trace(run_dir: Path) -> list[dict]:
    path = Path(run_dir) / "trace.jsonl"
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def run_stats(events: list[dict]) -> dict:
    """LLM calls, token totals and wall time for one run."""
    calls = [e for e in events if e["type"] == "llm_call"]
    end = next((e["data"] for e in events if e["type"] == "run_end"), {})
    input_tokens = sum(e["data"].get("input_tokens", 0) for e in calls)
    output_tokens = sum(e["data"].get("output_tokens", 0) for e in calls)
    return {
        "llm_calls": len(calls),
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "tokens": input_tokens + output_tokens,
        "seconds": end.get("seconds"),
    }


def rounds(events: list[dict]) -> dict[int, dict]:
    """Group node outputs by round: {round: {"plan", "coder_summary", "test_result", ...}}."""
    by_round: dict[int, dict] = {}
    for e in events:
        if e["type"] != "node_end" or e["round"] is None:
            continue
        data = by_round.setdefault(e["round"], {})
        for key in ("plan", "coder_summary", "test_result", "ui_results"):
            if key in e["data"]:
                data[key] = e["data"][key]
    return dict(sorted(by_round.items()))


def _quote(text: str) -> str:
    return "\n".join(f"> {line}" if line else ">" for line in text.strip().splitlines())


def _cell(text: str) -> str:
    return str(text).replace("|", "\\|").replace("\n", " ")


def _round_section(number: int, data: dict) -> list[str]:
    lines = [f"## Round {number}", ""]
    plan = data.get("plan")
    if plan:
        lines += ["**Plan**", "", plan["summary"], ""]
        if plan.get("files"):
            lines.append("Files: " + ", ".join(f"`{f}`" for f in plan["files"]))
            lines.append("")
        lines += [
            f"{i}. {step}" for i, step in enumerate(plan.get("steps", []), start=1)
        ]
        lines.append("")
    if "coder_summary" in data:
        lines += [
            "**Coder summary**",
            "",
            _quote(data["coder_summary"] or "(empty)"),
            "",
        ]
    result = data.get("test_result")
    if result:
        verdict = "passed" if result["passed"] else "failed"
        lines += [f"**Tests**: {verdict} ({result['summary']})", ""]
        lines += [f"- `{failure}`" for failure in result.get("failures", [])]
        if result.get("failures"):
            lines.append("")
    ui_results = data.get("ui_results")
    if ui_results:
        lines += ["**UI checks**", "", "| Goal | Status | Evidence |", "|---|---|---|"]
        lines += [
            f"| {_cell(r['goal'])} | {r['status']} | {_cell(r.get('evidence', ''))} |"
            for r in ui_results
        ]
        lines.append("")
        for r in ui_results:
            lines += [
                f"![{_cell(r['goal'])}]({shot})" for shot in r.get("screenshots", [])
            ]
        if any(r.get("screenshots") for r in ui_results):
            lines.append("")
    return lines


def write_report(run_dir: Path, issue: str) -> Path:
    """Write report.md for a finished run and return its path."""
    run_dir = Path(run_dir)
    events = load_trace(run_dir)
    start = next((e["data"] for e in events if e["type"] == "run_start"), {})
    end = next((e["data"] for e in events if e["type"] == "run_end"), {})
    stats = run_stats(events)
    patch_path = run_dir / "patch.diff"
    patch = patch_path.read_text(encoding="utf-8") if patch_path.exists() else ""

    lines = [
        f"# Run `{run_dir.name}`",
        "",
        "| | |",
        "|---|---|",
        f"| Task | `{start.get('task_id', '')}` |",
        f"| Mode | {'browser' if start.get('browser') else 'baseline'} |",
        f"| Status | **{end.get('status', 'unknown')}** |",
        f"| Fail reason | {end.get('fail_reason') or '-'} |",
        f"| Rounds | {end.get('rounds', '-')} |",
        f"| LLM calls | {stats['llm_calls']} |",
        f"| Tokens (in / out) | {stats['input_tokens']} / {stats['output_tokens']} |",
        f"| Time | {stats['seconds']} s |",
        "",
        "## Issue",
        "",
        _quote(issue),
        "",
    ]
    for number, data in rounds(events).items():
        lines += _round_section(number, data)
    lines += ["## Final patch", ""]
    lines += ["```diff", patch.rstrip(), "```"] if patch.strip() else ["(no changes)"]
    lines.append("")

    path = run_dir / "report.md"
    path.write_text("\n".join(lines), encoding="utf-8")
    return path
