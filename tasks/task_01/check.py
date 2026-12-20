"""Hidden acceptance check for task_01: DELETE must remove the todo with the given id.

Usage: python tasks/task_01/check.py <app_dir>
Prints {"passed": bool, "details": [...]} and exits 0 if passed, else 1.
"""

import json
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def start_app(app_dir):
    port = free_port()
    proc = subprocess.Popen(
        [sys.executable, "app.py", "--port", str(port)],
        cwd=app_dir,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    base = f"http://127.0.0.1:{port}"
    deadline = time.time() + 15
    while time.time() < deadline:
        if proc.poll() is not None:
            break
        try:
            with urllib.request.urlopen(base + "/healthz", timeout=1) as res:
                if res.read() == b"ok":
                    return proc, base
        except OSError:
            time.sleep(0.2)
    proc.kill()
    return None, None


def request(base, method, path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(base + path, data=data, method=method)
    if data is not None:
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=5) as res:
            raw = res.read()
            return res.status, json.loads(raw) if raw else None
    except urllib.error.HTTPError as err:
        raw = err.read()
        try:
            return err.code, json.loads(raw)
        except ValueError:
            return err.code, None


def todo_ids(base):
    return [t["id"] for t in request(base, "GET", "/api/todos")[1]["todos"]]


def run_checks(base):
    details = []
    for label, pick in [("first", 0), ("last", -1)]:
        before = todo_ids(base)
        if not before:
            details.append("todo list is unexpectedly empty")
            return details
        target = before[pick]
        status, _ = request(base, "DELETE", f"/api/todos/{target}")
        after = todo_ids(base)
        expected = [i for i in before if i != target]
        if status not in (200, 204):
            details.append(f"deleting {label} todo (id {target}) returned {status}")
        elif after != expected:
            details.append(
                f"deleting {label} todo (id {target}) left ids {after}, expected {expected}"
            )
    status, _ = request(base, "POST", "/api/todos", {"title": "Check item"})
    if status != 201:
        details.append(f"adding a todo returned {status}")
    status, _ = request(base, "DELETE", "/api/todos/9999")
    if status != 404:
        details.append(f"deleting a missing id returned {status}, expected 404")
    return details


def main():
    app_dir = Path(sys.argv[1]).resolve()
    proc, base = start_app(app_dir)
    if proc is None:
        details = ["app failed to start"]
    else:
        try:
            details = run_checks(base)
        except Exception as exc:  # noqa: BLE001 - any crash is a failed check
            details = [f"check crashed: {exc!r}"]
        finally:
            proc.terminate()
            proc.wait(timeout=5)
    passed = not details
    print(json.dumps({"passed": passed, "details": details}))
    sys.exit(0 if passed else 1)


if __name__ == "__main__":
    main()
