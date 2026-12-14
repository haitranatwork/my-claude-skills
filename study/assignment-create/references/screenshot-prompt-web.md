<!-- Copied from study/shared/assignment/screenshot-prompt-web.md by study/build.py. Edit that file, then run the build again. -->

# Evidence screenshots for {{name}}: web pages

Claude Code: take the evidence screenshots listed under "Jobs" on this Windows computer. Each one is a full-screen picture of a web page in Chrome, with the words that support one sentence of the user's draft marked in yellow, saved as `screenshots\screenshot-NN.png` in the user's resources folder. You open each page and mark the words with the Claude in Chrome tools; the helper at the end of this file saves the screen. Without those tools, ask the user to start you again with `claude --chrome`.

Run every command in the user's resources folder, where the user starts you. In the commands, PROMPT stands for the full path of this file in double quotes. Use `py` in place of `python` when `python` is not found.

## Steps

1. **Save the helper.** Copy it out of this file with this command:

   ```
   python -c "import os,sys,tempfile;t=open(sys.argv[1],encoding='utf-8-sig').read();a=t.rindex('# evidence_helper.py begins');b=t.rindex('# evidence_helper.py ends');p=os.path.join(tempfile.gettempdir(),'evidence_helper.py');open(p,'w',encoding='utf-8').write(t[a:b]);print(p)" PROMPT
   ```

   It prints the path of the saved helper. HELPER stands for that path in double quotes.
2. **Check.** Run `python HELPER check PROMPT`. This step is done when it prints `ready`. Settle each `problem:` line, then check again: install Pillow as the line says, or ask the user to unlock the screen, or whether to replace a screenshot that another post or assignment holds. When the user agrees to replace one, add `--replace` to that job's command.
3. **Take each job,** in order. Tell the user first that each job ends with Chrome coming to the front for a moment.
   1. **Open** the job's `url` in a new tab. When the page asks for a login or shows something other than the job's page, the job gets the problem `page not shown`: go on to the next job.
   2. **Find the words** at the job's `place`: the heading the page shows, then the paragraph number under it, or the table and row. Take the shortest run of words there, in one paragraph or table row, that says what the job's `sentence` claims, and add words until the run occurs only once on the page. When the job has a `quote`, those are the words.
   3. **Mark them.** Run this script in the tab, with WORDS as a JavaScript string of the words exactly as the page shows them. It marks the words in yellow and keeps them in the middle of the window, also when the window grows:

      ```js
      ((words) => {
        const selection = getSelection();
        selection.removeAllRanges();
        if (!window.find(words, false, false, true, false, false, false)) return "not found";
        const range = selection.getRangeAt(0).cloneRange();
        selection.removeAllRanges();
        const style = document.createElement("style");
        style.textContent = "::highlight(evidence) { background-color: #ffe23f; color: inherit; }";
        document.head.appendChild(style);
        CSS.highlights.set("evidence", new Highlight(range));
        const center = () => {
          const box = range.getBoundingClientRect();
          window.scrollBy(0, box.top + box.height / 2 - window.innerHeight / 2);
        };
        center();
        window.addEventListener("resize", center);
        return "marked";
      })(WORDS)
      ```

      It returns `marked`, or `not found` when the page holds the words in another form: copy them from the page's text again.
   4. **Save the screen.** Make the tab the one its window shows, then run `python HELPER shot PROMPT N --title "TITLE"`, with TITLE a few words of the tab's title. The helper brings that Chrome window to the front, maximizes it, and saves the full screen.
   5. **Look** at the saved picture. This job is done when the yellow words show in it and say what the sentence claims; otherwise mark the words again and save again.
4. **Report.** This step is done when each job is saved or has a problem. Give the user a table of the jobs: job, screenshot, web page, and `saved` or the problem. Under it, say for each problem what the user can do. The report names each place; the screenshots show the words.

## Jobs

{{table}}

```json
{{jobs}}
```

## Helper

````python
# evidence_helper.py begins
{{helper}}
# evidence_helper.py ends
````
