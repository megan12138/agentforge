from agentforge.graph import evaluate, route_after_evaluator, route_after_tester

UI_CHECK = {"goal": "count updates", "criteria": "#count drops by one after ticking"}
PASSED = {"passed": True, "summary": "8 passed", "failures": []}
FAILED = {
    "passed": False,
    "summary": "1 failed, 7 passed",
    "failures": ["FAILED tests/test_api.py::test_x - assert 500 == 400"],
}


def state(**overrides):
    base = {
        "browser": False,
        "round": 0,
        "plan": {"summary": "", "files": [], "steps": [], "ui_checks": [UI_CHECK]},
        "test_result": PASSED,
        "ui_results": [],
    }
    return base | overrides


# ---------- route_after_tester ----------


def test_tests_failed_goes_to_evaluator():
    assert route_after_tester(state(test_result=FAILED, browser=True)) == "evaluator"


def test_tests_passed_without_browser_goes_to_evaluator():
    assert route_after_tester(state(browser=False)) == "evaluator"


def test_tests_passed_with_browser_and_ui_checks_goes_to_browser_verify():
    assert route_after_tester(state(browser=True)) == "browser_verify"


def test_browser_without_ui_checks_goes_to_evaluator():
    plan = {"summary": "", "files": [], "steps": [], "ui_checks": []}
    assert route_after_tester(state(browser=True, plan=plan)) == "evaluator"


# ---------- evaluate + route_after_evaluator ----------


def test_failed_with_rounds_left_goes_back_to_planner():
    update = evaluate(state(test_result=FAILED, round=0), max_revisions=2)
    assert update["status"] == "running"
    assert update["round"] == 1
    assert update["feedback"] == FAILED["failures"]
    assert route_after_evaluator(state() | update) == "planner"


def test_failed_on_last_round_ends():
    update = evaluate(state(test_result=FAILED, round=2), max_revisions=2)
    assert update["status"] == "failed"
    assert update["fail_reason"] == "tests_failed"
    assert "round" not in update
    assert route_after_evaluator(state() | update) == "end"


def test_passed_ends():
    update = evaluate(state(), max_revisions=2)
    assert update["status"] == "passed"
    assert route_after_evaluator(state() | update) == "end"


def test_ui_checks_marked_not_run_when_browser_skipped():
    update = evaluate(state(ui_results=[]))
    assert update["ui_results"] == [
        {
            "goal": UI_CHECK["goal"],
            "status": "not_run",
            "evidence": "",
            "screenshots": [],
        }
    ]
    assert update["status"] == "passed"


def test_failed_ui_check_blocks_pass_and_becomes_feedback():
    ui = [
        {
            "goal": UI_CHECK["goal"],
            "status": "failed",
            "evidence": "count stayed 2",
            "screenshots": [],
        }
    ]
    update = evaluate(state(ui_results=ui, round=2), max_revisions=2)
    assert update["status"] == "failed"
    assert update["fail_reason"] == "ui_checks_failed"
    assert len(update["feedback"]) == 1
    assert UI_CHECK["criteria"] in update["feedback"][0]
    assert "count stayed 2" in update["feedback"][0]
