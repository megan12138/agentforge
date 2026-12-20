import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import create_app


@pytest.fixture
def client():
    return create_app().test_client()


def ids(client):
    return [t["id"] for t in client.get("/api/todos").get_json()["todos"]]


def test_healthz(client):
    assert client.get("/healthz").get_data(as_text=True) == "ok"


def test_list_todos(client):
    todos = client.get("/api/todos").get_json()["todos"]
    assert len(todos) == 3
    assert set(todos[0]) == {"id", "title", "done"}


def test_add_todo(client):
    res = client.post("/api/todos", json={"title": "  Learn Flask  "})
    assert res.status_code == 201
    todo = res.get_json()
    assert todo["title"] == "Learn Flask"
    assert todo["done"] is False
    assert todo["id"] in ids(client)


@pytest.mark.parametrize("title", ["", "   "])
def test_empty_title_returns_400(client, title):
    res = client.post("/api/todos", json={"title": title})
    assert res.status_code == 400
    assert res.get_json() == {"error": "Title cannot be empty"}
    assert len(ids(client)) == 3


def test_delete_removes_only_that_item(client):
    before = ids(client)
    target = before[0]
    res = client.delete(f"/api/todos/{target}")
    assert res.status_code == 204
    assert ids(client) == [i for i in before if i != target]


def test_delete_missing_returns_404(client):
    assert client.delete("/api/todos/999").status_code == 404


def test_toggle_done(client):
    target = ids(client)[0]
    first = client.patch(f"/api/todos/{target}").get_json()
    assert first["done"] is True
    second = client.patch(f"/api/todos/{target}").get_json()
    assert second["done"] is False
