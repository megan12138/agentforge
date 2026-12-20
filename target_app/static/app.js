const form = document.getElementById("new-form");
const input = document.getElementById("new-title");
const errorEl = document.getElementById("error");
const listEl = document.getElementById("todo-list");
const countEl = document.getElementById("count");

let todos = [];

function showError(message) {
  errorEl.textContent = message;
  errorEl.hidden = !message;
}

function updateCount() {
  countEl.textContent = todos.filter((t) => !t.done).length;
}

function render() {
  listEl.innerHTML = "";
  for (const todo of todos) {
    const li = document.createElement("li");
    li.dataset.id = todo.id;
    li.classList.toggle("done", todo.done);

    const checkbox = document.createElement("input");
    checkbox.type = "checkbox";
    checkbox.checked = todo.done;
    checkbox.addEventListener("change", () => toggleTodo(todo.id, li));

    const title = document.createElement("span");
    title.className = "title";
    title.textContent = todo.title;

    const del = document.createElement("button");
    del.className = "delete-btn";
    del.textContent = "Delete";
    del.addEventListener("click", () => deleteTodo(todo.id));

    li.append(checkbox, title, del);
    listEl.appendChild(li);
  }
  updateCount();
}

async function loadTodos() {
  const res = await fetch("/api/todos");
  const data = await res.json();
  todos = data.todos;
  render();
}

async function addTodo() {
  const res = await fetch("/api/todos", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ title: input.value }),
  });
  if (!res.ok) {
    const data = await res.json().catch(() => ({}));
    showError(data.error || "Something went wrong");
    return;
  }
  showError("");
  input.value = "";
  await loadTodos();
}

async function toggleTodo(id, li) {
  const res = await fetch(`/api/todos/${id}`, { method: "PATCH" });
  if (!res.ok) return;
  const updated = await res.json();
  const todo = todos.find((t) => t.id === id);
  todo.done = updated.done;
  li.classList.toggle("done", todo.done);
  updateCount();
}

async function deleteTodo(id) {
  const res = await fetch(`/api/todos/${id}`, { method: "DELETE" });
  if (!res.ok) return;
  await loadTodos();
}

form.addEventListener("submit", (event) => {
  event.preventDefault();
  addTodo();
});

loadTodos();
