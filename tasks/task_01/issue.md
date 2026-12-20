# Deleting a todo removes the wrong item

## Steps to reproduce

1. Start the app and open the page.
2. Click **Delete** next to the first todo, "Buy milk".

## Expected

"Buy milk" disappears and every other todo stays in the list.

## Actual

"Buy milk" is still there, but a different todo disappears instead. Sometimes
clicking Delete on the last todo does nothing at all.
