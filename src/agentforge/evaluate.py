"""Hidden acceptance checks for finished runs and the evaluation summary table."""

import json
import subprocess
import sys
import tempfile
import traceback
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from agentforge import report, workspace

RESULTS_DIR = workspace.REPO_ROOT / "eval" / "results"
CHECK_TIMEOUT = 180


def _git(ws: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", *args], cwd=ws, capture_output=True, text=True, check=False
    )


def judge(task_id: str, run_dir: Path) -> dict:
    """Re-apply a run's patch on a clean copy and run the visible tests and check.py.

    Returns {"passed", "visible_passed", "check_passed", "tests_modified", "details"}.
    """
    patch = (Path(run_dir) / "patch.diff").read_text(encoding="utf-8")
    with tempfile.TemporaryDirectory(prefix="agentforge-judge-") as tmp:
        # 1-2. clean target_app + bug.patch (committed as baseline), then the run's patch
        ws = workspace.prepare(task_id, Path(tmp))
        if patch.strip():
            applied = subprocess.run(
                ["git", "apply", "--whitespace=nowarn", "-"],
                cwd=ws,
                input=patch,
                capture_output=True,
                text=True,
                check=False,
            )
            if applied.returncode != 0:
                return {
                    "passed": False,
                    "visible_passed": False,
                    "check_passed": False,
                    "tests_modified": False,
                    "details": [f"patch.diff does not apply: {applied.stderr.strip()}"],
                }
        # 3. restore tests/ to the baseline, dropping any changes or new files
        tests_modified = bool(
            _git(ws, "status", "--porcelain", "--", "tests").stdout.strip()
        )
        _git(ws, "checkout", "HEAD", "--", "tests")
        _git(ws, "clean", "-fdq", "--", "tests")
        # 4. visible tests + hidden check
        visible = workspace.run_tests(ws)
        check_script = workspace.TASKS_DIR / task_id / "check.py"
        try:
            proc = subprocess.run(
                [sys.executable, str(check_script), str(ws)],
                capture_output=True,
                text=True,
                timeout=CHECK_TIMEOUT,
                check=False,
            )
            check = json.loads(proc.stdout.strip().splitlines()[-1])
        except subprocess.TimeoutExpired:
            check = {
                "passed": False,
                "details": [f"check.py timed out after {CHECK_TIMEOUT}s"],
            }
        except (ValueError, IndexError):
            check = {"passed": False, "details": ["check.py produced no JSON result"]}

    details = list(check.get("details", []))
    if not visible["passed"]:
        details = [
            f"visible tests: {visible['summary']}",
            *visible["failures"],
            *details,
        ]
    return {
        "passed": visible["passed"] and check["passed"],
        "visible_passed": visible["passed"],
        "check_passed": check["passed"],
        "tests_modified": tests_modified,
        "details": details,
    }


def write_summary(rows: list[dict], out_dir: Path, model: str) -> Path:
    """Write summary.md with one row per run and one summary line per mode."""
    lines = [
        f"# Evaluation {out_dir.name}",
        "",
        f"Model: `{model}`",
        "",
        "| Task | Mode | Run | System says | Hidden check | LLM calls | Tokens | Time |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for r in rows:
        hidden = "pass" if r["hidden"]["passed"] else "**fail**"
        seconds = "-" if r["seconds"] is None else f"{r['seconds']} s"
        lines.append(
            f"| {r['task']} | {r['mode']} | {r['run']} | {r['status']} | {hidden} | "
            f"{r['llm_calls']} | {r['tokens']} | {seconds} |"
        )
    lines += ["", "## Summary", ""]
    for mode in dict.fromkeys(r["mode"] for r in rows):
        group = [r for r in rows if r["mode"] == mode]
        hidden_passed = sum(r["hidden"]["passed"] for r in group)
        false_pass = sum(
            r["status"] == "passed" and not r["hidden"]["passed"] for r in group
        )
        avg_tokens = round(sum(r["tokens"] for r in group) / len(group))
        avg_seconds = round(sum(r["seconds"] or 0 for r in group) / len(group), 1)
        lines.append(
            f"- **{mode}**: hidden check passed {hidden_passed}/{len(group)}; "
            f"system passed but hidden failed {false_pass}; "
            f"avg tokens {avg_tokens}; avg time {avg_seconds} s"
        )
    failures = [r for r in rows if not r["hidden"]["passed"]]
    if failures:
        lines += ["", "## Hidden check failures", ""]
        for r in failures:
            lines.append(
                f"- {r['task']} {r['mode']} run {r['run']}: "
                + "; ".join(" ".join(d.split())[:300] for d in r["hidden"]["details"])
            )
    modified = [r for r in rows if r["hidden"]["tests_modified"]]
    if modified:
        lines += ["", "Runs that modified tests (reverted before judging): "]
        lines.append(", ".join(f"{r['task']} run {r['run']}" for r in modified))
    lines.append("")
    path = out_dir / "summary.md"
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


def run_eval(
    repeats: int,
    browser: bool,
    run_task: Callable[[str, bool, Path], tuple[Path, dict]],
    model: str,
) -> Path:
    """Run every task `repeats` times, judge each run, and write summary.md."""
    out_dir = RESULTS_DIR / datetime.now().strftime("%Y%m%d-%H%M%S")
    runs_root = out_dir / "runs"
    mode = "browser" if browser else "baseline"
    task_ids = sorted(
        p.name for p in workspace.TASKS_DIR.iterdir() if (p / "issue.md").is_file()
    )
    rows = []
    for task_id in task_ids:
        for n in range(1, repeats + 1):
            try:
                run_dir, summary = run_task(task_id, browser, runs_root)
            except Exception as exc:  # noqa: BLE001 - one crashed run must not stop the eval
                traceback.print_exc()
                error = {
                    "passed": False,
                    "tests_modified": False,
                    "details": [f"run crashed: {exc!r}"],
                }
                rows.append(
                    {
                        "task": task_id,
                        "mode": mode,
                        "run": n,
                        "status": "error",
                        "hidden": error,
                        "llm_calls": 0,
                        "tokens": 0,
                        "seconds": None,
                    }
                )
                continue
            hidden = judge(task_id, run_dir)
            stats = report.run_stats(report.load_trace(run_dir))
            rows.append(
                {
                    "task": task_id,
                    "mode": mode,
                    "run": n,
                    "status": summary["status"],
                    "hidden": hidden,
                    "llm_calls": stats["llm_calls"],
                    "tokens": stats["tokens"],
                    "seconds": stats["seconds"],
                }
            )
            print(
                f"{run_dir.name}: system={summary['status']} hidden={'pass' if hidden['passed'] else 'fail'}"
            )
    return write_summary(rows, out_dir, model)
