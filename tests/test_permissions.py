import pytest

from agentforge.harness import TESTS_DENIED, check_permission


@pytest.fixture
def ws(tmp_path):
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_api.py").write_text("")
    (tmp_path / "app.py").write_text("")
    return tmp_path


def test_normal_path_allowed(ws):
    assert check_permission(ws, "read_file", {"path": "app.py"}) is None
    assert check_permission(ws, "edit_file", {"path": "app.py"}) is None
    assert check_permission(ws, "create_file", {"path": "static/new.js"}) is None


def test_list_files_default_path_allowed(ws):
    assert check_permission(ws, "list_files", {"path": "."}) is None


def test_tool_without_path_allowed(ws):
    assert check_permission(ws, "search_code", {"pattern": "delete"}) is None


@pytest.mark.parametrize("path", ["../x", "static/../../x"])
def test_parent_escape_denied(ws, path):
    assert check_permission(ws, "read_file", {"path": path}) is not None


def test_absolute_path_denied(ws):
    assert check_permission(ws, "read_file", {"path": "/etc/passwd"}) is not None


def test_git_dir_denied(ws):
    assert check_permission(ws, "read_file", {"path": ".git/config"}) is not None


@pytest.mark.parametrize("path", [".env", ".env.local"])
def test_env_file_denied(ws, path):
    assert check_permission(ws, "read_file", {"path": path}) is not None


@pytest.mark.parametrize("tool", ["edit_file", "create_file"])
def test_writing_tests_denied(ws, tool):
    assert check_permission(ws, tool, {"path": "tests/test_api.py"}) == TESTS_DENIED


def test_reading_tests_allowed(ws):
    assert check_permission(ws, "read_file", {"path": "tests/test_api.py"}) is None
