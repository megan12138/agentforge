# "Items left" counter does not change when I check off a todo

## Steps to reproduce

1. Start the app and open the page. The footer says "2 items left".
2. Tick the checkbox next to "Buy milk".

## Expected

The footer changes to "1 items left" right away. Unticking the box brings it
back to 2.

## Actual

The todo is crossed out, but the footer still says "2 items left". The number
only becomes correct after reloading the page.
