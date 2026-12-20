"""Hidden acceptance check for task_02: empty titles get a 400 and a visible #error.

Usage: python tasks/task_02/check.py <app_dir>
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


def check_backend(base):
    details = []
    for label, title in [("empty title", ""), ("whitespace title", "   ")]:
        status, body = request(base, "POST", "/api/todos", {"title": title})
        if status != 400:
            details.append(f"{label} returned {status}")
        elif body != {"error": "Title cannot be empty"}:
            details.append(f"{label} returned unexpected body {body}")
    status, _ = request(base, "POST", "/api/todos", {"title": "Valid item"})
    if status != 201:
        details.append(f"valid title returned {status}")
    return details


def check_ui(base):
    details = []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            page = browser.new_page()
            page.goto(base + "/")
            page.wait_for_selector("#todo-list li[data-id]", timeout=5000)
            page.fill("#new-title", "")
            page.click("#add-btn")
            error = page.locator("#error")
            try:
                expect(error).to_be_visible(timeout=3000)
                expect(error).not_to_have_text("", timeout=1000)
            except AssertionError:
                details.append("#error not visible")
                return details
            page.fill("#new-title", "UI item")
            page.click("#add-btn")
            try:
                expect(page.locator("#todo-list li", has_text="UI item")).to_have_count(
                    1, timeout=3000
                )
                expect(error).to_be_hidden(timeout=3000)
            except AssertionError:
                details.append("adding a valid todo after an error did not work")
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
            details = check_backend(base) + check_ui(base)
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
