#!/usr/bin/env bash
# Temporary task validator: for each task, check.py must pass on the clean app
# and fail after bug.patch is applied. task_03's visible tests must still pass
# on the patched app. Run from anywhere: bash scripts/validate_tasks.sh
set -uo pipefail

REPO="$(cd "$(dirname "$0")/.." && pwd)"
cd "$REPO"
TMP_ROOT="$(mktemp -d)"
trap 'rm -rf "${TMP_ROOT:?}"' EXIT

failures=0
ok()   { echo "  PASS  $1"; }
fail() { echo "  FAIL  $1"; failures=$((failures + 1)); }

copy_app() {
  local dest="$TMP_ROOT/$1"
  mkdir -p "$dest"
  cp -R target_app/. "$dest/"
  find "$dest" -name __pycache__ -type d -prune -exec rm -rf {} +
  echo "$dest"
}

echo "== visible tests on clean app"
if uv run pytest -q -p no:cacheprovider target_app/tests >/dev/null 2>&1; then
  ok "visible tests pass"
else
  fail "visible tests fail on clean app"
fi

for task_dir in tasks/task_*/; do
  task="$(basename "$task_dir")"
  echo "== $task"

  clean="$(copy_app "$task-clean")"
  out="$(uv run python "$task_dir/check.py" "$clean")"
  if [ $? -eq 0 ]; then ok "clean app passes check: $out"; else fail "clean app fails check: $out"; fi

  buggy="$(copy_app "$task-bug")"
  if ! (cd "$buggy" && git apply "$REPO/$task_dir/bug.patch"); then
    fail "bug.patch does not apply"
    continue
  fi
  out="$(uv run python "$task_dir/check.py" "$buggy")"
  if [ $? -ne 0 ]; then ok "patched app fails check: $out"; else fail "patched app passes check: $out"; fi

  if uv run pytest -q -p no:cacheprovider "$buggy/tests" >/dev/null 2>&1; then
    visible="pass"
  else
    visible="fail"
  fi
  if [ "$task" = "task_03" ]; then
    if [ "$visible" = "pass" ]; then ok "visible tests still pass on patched app"; else fail "visible tests fail on patched app"; fi
  else
    echo "  INFO  visible tests on patched app: $visible"
  fi
done

echo
if [ "$failures" -eq 0 ]; then echo "ALL TASKS VALID"; else echo "$failures problem(s) found"; fi
exit "$failures"
