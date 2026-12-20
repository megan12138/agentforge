"""Hidden acceptance check for task_03: #count updates when a checkbox is toggled.

Usage: python tasks/task_03/check.py <app_dir>
Prints {"passed": bool, "details": [...]} and exits 0 if passed, else 1.
"""

import json
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import expect, sync_playwright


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


def get_todos(base):
    with urllib.request.urlopen(base + "/api/todos", timeout=5) as res:
        return json.loads(res.read())["todos"]


def check_count(page, expected, when, details):
    try:
        expect(page.locator("#count")).to_have_text(str(expected), timeout=3000)
    except AssertionError:
        actual = page.locator("#count").inner_text()
        details.append(f"#count is {actual} {when}, expected {expected}")


def check_ui(base):
    details = []
    todos = get_todos(base)
    remaining = sum(not t["done"] for t in todos)
    open_todo = next((t for t in todos if not t["done"]), None)
    if open_todo is None:
        return ["no open todo to toggle"]
    with sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            page = browser.new_page()
            page.goto(base + "/")
            page.wait_for_selector("#todo-list li[data-id]", timeout=5000)
            check_count(page, remaining, "on page load", details)
            checkbox = page.locator(
                f'#todo-list li[data-id="{open_todo["id"]}"] input[type=checkbox]'
            )
            checkbox.check()
            check_count(page, remaining - 1, "after checking a todo", details)
            checkbox.uncheck()
            check_count(page, remaining, "after unchecking it again", details)
            page.reload()
            page.wait_for_selector("#todo-list li[data-id]", timeout=5000)
            check_count(page, remaining, "after reload", details)
        finally:
            browser.close()
    return details


def main():
    app_dir = Path(sys.argv[1]).resolve()
    proc, base = start_app(app_dir)
    if proc is None:
        details = ["app failed to start"]
    else:
        try:
            details = check_ui(base)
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
