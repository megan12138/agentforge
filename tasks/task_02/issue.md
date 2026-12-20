# No feedback when adding an empty todo

## Steps to reproduce

1. Start the app and open the page.
2. Leave the input box empty (or type only spaces).
3. Click **Add**.

## Expected

The page shows a message saying the title cannot be empty, and no todo is added.

## Actual

Nothing happens on the page. There is no message at all, so it looks like the
button is broken. In the browser's network tab the request comes back as
`500 Internal Server Error`.
