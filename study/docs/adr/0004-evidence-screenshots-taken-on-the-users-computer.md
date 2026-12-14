# Evidence screenshots are taken on the user's computer

The skills that write drafts used to make evidence screenshots on claude.ai, as crops of the uploaded file with the quoted words painted yellow, but the user wants pictures of their own files in their own apps: the PDF in Foxit Reader or the .md or .txt file in Notepad, one quote selected, the whole screen, saved as `screenshot-NN.png` in their resources folder. claude.ai cannot reach the user's computer, so `forum-post-create`, `forum-post-reply`, and `assignment-create` now deliver screenshot prompts that Claude Code follows there. Each prompt carries `evidence_helper.py`, which opens the file, searches for the quote, selects it, checks the selection by copying it, and saves the screen.

## Considered Options

- Crops made on claude.ai (the old way): nothing to run on the user's computer, but the picture is not the user's own file in the user's own app.
- Claude Desktop with computer use: it can work Foxit Reader, but it cannot save a screenshot as a file.
- VS Code for .md files: computer use can only click in it, and its command line cannot select a search result. Notepad's find box and keyboard selection work with key presses alone.
- The helper as a separate download: one more file for the user to save, and one that can fall out of step with the prompts. Inside each prompt, it always matches the prompt's jobs.

## Consequences

- A quote is one run of words on one page, at most 40 words, because one selection covers it. The ` ... ` form of a quote is gone.
- The helper runs on Windows only. It finds Foxit Reader's find box and page box by their window classes, so a newer Foxit may need a helper change. It types with the keyboard, so the user leaves the mouse and keyboard alone while it runs.
- Chats for one unit share a resources folder, so screenshot numbers could repeat: the input templates ask for the last screenshot number, and the helper keeps a screenshot that another post or assignment holds unless the user agrees to replace it.
- Web pages get screenshots too: Claude Code marks the words with Claude in Chrome, so an entry under the web page limit gets a picture although it has no quote.
