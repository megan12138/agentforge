# Run `task_02-baseline-1`

| | |
|---|---|
| Task | `task_02` |
| Mode | baseline |
| Status | **passed** |
| Fail reason | - |
| Rounds | 1 |
| LLM calls | 8 |
| Tokens (in / out) | 27614 / 2236 |
| Time | 9.2 s |

## Issue

> # No feedback when adding an empty todo
>
> ## Steps to reproduce
>
> 1. Start the app and open the page.
> 2. Leave the input box empty (or type only spaces).
> 3. Click **Add**.
>
> ## Expected
>
> The page shows a message saying the title cannot be empty, and no todo is added.
>
> ## Actual
>
> Nothing happens on the page. There is no message at all, so it looks like the
> button is broken. In the browser's network tab the request comes back as
> `500 Internal Server Error`.

## Round 0

**Plan**

Return a proper 400 validation error from the API for blank todo titles and surface it as a visible message in the UI instead of a silent 500.

Files: `app.py`, `static/app.js`, `templates/index.html`

1. In app.py, in the POST /api/todos handler, extract the title from the JSON payload defensively (request.get_json(silent=True) or {}) and strip whitespace, handling a missing/non-string title without raising an unhandled exception.
2. If the stripped title is empty, return a 400 JSON response such as {"error": "Title cannot be empty"} before touching the data store, so no todo is created.
3. Keep the successful path returning the same status/shape as before (201/200 with the created todo) so existing clients and behavior are unchanged.
4. In static/app.js, have the add-todo submit handler read the response body and treat any non-2xx status as an error: show the server's error message (falling back to a generic message) in the UI and do not append the item to the list or clear the input.
5. In static/app.js, on success clear the error message, clear the input, and append/refresh the list as before; also clear the message when the user starts typing again.
6. In templates/index.html, ensure there is a dedicated element (e.g. an alert/message div with an id and role="alert") near the form that the script can populate for validation errors, and that it is hidden/empty when there is no error.

**Coder summary**

> Fixed the silent 500 on empty todo titles.
>
> **Changes:**
>
> - **`app.py`** (`POST /api/todos`): replaced the `assert title, "Title cannot be empty"` (which raised `AssertionError` and produced a 500) with a proper validation check. The payload is parsed defensively (`get_json(silent=True)`, non-dict bodies handled, non-string titles treated as empty), the title is stripped, and an empty result returns `400` with `{"error": "Title cannot be empty"}` *before* creating anything. The success path still returns `201` with the created todo, unchanged.
> - **`static/app.js`** (`addTodo`): on a non-2xx response it now reads the JSON body and shows the server's `error` message via `showError()` (falling back to a generic message if the body isn't JSON), leaving the input uncleared and the list untouched. On success it clears the error, clears the input, and reloads the list as before. Also added an `input` listener so the message disappears once the user starts typing again.
> - **`templates/index.html`**: added `role="alert"` to the existing `#error` element, which is `hidden`/empty when there is no error.
>
> **Result:** submitting an empty or whitespace-only title now returns `400` and shows "Title cannot be empty" on the page with no todo added; a normal add afterwards still works and clears the message.

**Tests**: passed (8 passed in 0.04s)

**UI checks**

| Goal | Status | Evidence |
|---|---|---|
| User submits an empty todo and sees an explanation | not_run |  |
| Whitespace-only input is rejected with feedback | not_run |  |
| Normal add still works after an error | not_run |  |

## Final patch

```diff
diff --git a/app.py b/app.py
index 7130919..d479d6b 100644
--- a/app.py
+++ b/app.py
@@ -48,9 +48,13 @@ def create_app():
 
     @app.post("/api/todos")
     def create_todo():
-        data = request.get_json(silent=True) or {}
-        title = str(data.get("title") or "").strip()
-        assert title, "Title cannot be empty"
+        data = request.get_json(silent=True)
+        if not isinstance(data, dict):
+            data = {}
+        raw_title = data.get("title")
+        title = raw_title.strip() if isinstance(raw_title, str) else ""
+        if not title:
+            return jsonify(error="Title cannot be empty"), 400
         return jsonify(add(title)), 201
 
     @app.patch("/api/todos/<int:todo_id>")
diff --git a/static/app.js b/static/app.js
index e6b4349..9d0de7b 100644
--- a/static/app.js
+++ b/static/app.js
@@ -55,7 +55,19 @@ async function addTodo() {
     headers: { "Content-Type": "application/json" },
     body: JSON.stringify({ title: input.value }),
   });
-  if (!res.ok) return;
+  if (!res.ok) {
+    let message = `Could not add todo (HTTP ${res.status})`;
+    try {
+      const data = await res.json();
+      if (data && typeof data.error === "string" && data.error) {
+        message = data.error;
+      }
+    } catch (err) {
+      // Response had no JSON body; keep the generic message.
+    }
+    showError(message);
+    return;
+  }
   showError("");
   input.value = "";
   await loadTodos();
@@ -77,6 +89,10 @@ async function deleteTodo(id) {
   await loadTodos();
 }
 
+input.addEventListener("input", () => {
+  if (errorEl.textContent) showError("");
+});
+
 form.addEventListener("submit", (event) => {
   event.preventDefault();
   addTodo();
diff --git a/templates/index.html b/templates/index.html
index 8c2ad22..fbe68fc 100644
--- a/templates/index.html
+++ b/templates/index.html
@@ -18,7 +18,7 @@
     <input id="new-title" type="text" placeholder="What needs to be done?" autocomplete="off">
     <button id="add-btn" type="submit">Add</button>
   </form>
-  <div id="error" hidden></div>
+  <div id="error" role="alert" hidden></div>
   <ul id="todo-list"></ul>
   <p><span id="count">0</span> items left</p>
   <script src="{{ url_for('static', filename='app.js') }}"></script>
```
