"""Prepare per-run workspaces, run the visible tests, and diff against the baseline."""

import os
import shutil
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
TARGET_APP = REPO_ROOT / "target_app"
TASKS_DIR = REPO_ROOT / "tasks"
TEST_TIMEOUT = 120
# Wide enough that pytest does not truncate failure messages in its summary.
TEST_COLUMNS = "200"


def _git(ws: Path, *args: str) -> str:
    result = subprocess.run(
        [
            "git",
            "-c",
            "user.name=agentforge",
            "-c",
            "user.email=agentforge@localhost",
            *args,
        ],
        cwd=ws,
        check=True,
        capture_output=True,
        text=True,
    )
    return result.stdout


def prepare(task_id: str, run_dir: Path) -> Path:
    """Copy target_app into run_dir/workspace, apply the task's bug, commit it as baseline."""
    patch = TASKS_DIR / task_id / "bug.patch"
    if not patch.is_file():
        raise FileNotFoundError(f"unknown task: {task_id}")
    ws = Path(run_dir) / "workspace"
    shutil.copytree(
        TARGET_APP, ws, ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache")
    )
    # git init before apply: run dirs live inside this repo, and `git apply` run
    # inside another repo's subdirectory would silently skip the patch.
    _git(ws, "init", "-q")
    (ws / ".git" / "info" / "exclude").write_text("__pycache__/\n.pytest_cache/\n")
    _git(ws, "apply", str(patch))
    _git(ws, "add", "-A")
    _git(ws, "commit", "-q", "-m", "baseline")
    return ws


def run_tests(ws: Path) -> dict:
    """Run the visible tests. Returns {"passed", "summary", "failures"}."""
    try:
        result = subprocess.run(
            [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "tests"],
            cwd=ws,
            env={**os.environ, "COLUMNS": TEST_COLUMNS},
            check=False,
            capture_output=True,
            text=True,
            timeout=TEST_TIMEOUT,
        )
    except subprocess.TimeoutExpired:
        summary = f"tests timed out after {TEST_TIMEOUT}s"
        return {"passed": False, "summary": summary, "failures": [summary]}
    lines = [line for line in result.stdout.splitlines() if line.strip()]
    summary = lines[-1] if lines else result.stderr.strip()[-500:]
    failures = [line for line in lines if line.startswith(("FAILED ", "ERROR "))]
    passed = result.returncode == 0
    if not passed and not failures:
        failures = [summary or f"pytest exited with code {result.returncode}"]
    return {"passed": passed, "summary": summary, "failures": failures}


def diff(ws: Path) -> str:
    """Return all changes (including new files) relative to the baseline commit."""
    _git(ws, "add", "-A")
    return _git(ws, "diff", "--cached", "HEAD")
