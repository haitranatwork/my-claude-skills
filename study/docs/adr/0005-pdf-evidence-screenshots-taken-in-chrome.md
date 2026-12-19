# PDF evidence screenshots are taken in Chrome

The user wants PDF evidence screenshots taken in Chrome instead of Foxit Reader. `evidence_helper.py` opens each PDF in a new Chrome window at the quote's page, zoomed so the whole page shows (`#page=N&view=Fit`). It does not search in Chrome: pypdfium2 wraps PDFium, the engine Chrome shows PDFs with, so the helper reads the quote's place on the page from the file, drags the mouse from the quote's first character to its last, and checks the selection by copying it. This replaces the Foxit Reader parts of ADR 0004: the PDF app in its first paragraph, and the window classes and the keyboard-only work in its Consequences.

## Considered Options

- Chrome's find bar (Ctrl+F): no need to place the quote, but closing the bar clears the selection, and an open bar stands in the screenshot.

## Consequences

- The user's computer needs pypdfium2 as well as Pillow. The helper's `check` names what is missing.
- The helper works the mouse as well as the keyboard, so the user leaves both alone while it runs.
- The helper finds the page on the screen by the color of its edges and expects Chrome to lay the page out as PDFium does, so a change to Chrome's PDF viewer may need a helper change.
- A PDF that does not allow copying cannot be checked by copying: Claude Code looks at the screenshot instead.
- The helper closes each Chrome window it opens, unless it is Chrome's only window. Foxit Reader stays the user's default app for PDFs.
