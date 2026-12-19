<!-- Copied from study/shared/assignment/screenshot-prompt-files.md by study/build.py. Edit that file, then run the build again. -->

# Evidence screenshots for {{name}}: files

Claude Code: take the evidence screenshots listed under "Jobs" on this Windows computer. Each one is a full-screen picture of one quote selected in the user's own file, a PDF in Chrome or a .md or .txt file in Notepad, saved as `screenshots\screenshot-NN.png` in the user's resources folder. The helper at the end of this file does each job: it opens the file (a PDF in a new Chrome window at the quote's page, zoomed so the whole page shows), finds the quote, selects it, checks the selection by copying it, and saves the screen.

Run every command in the user's resources folder, the folder that holds the course files, where the user starts you. When the folder you run in does not hold the files the jobs name, ask the user for the resources folder first. In the commands, PROMPT stands for the full path of this file in double quotes. Use `py` in place of `python` when `python` is not found.

## Steps

1. **Save the helper.** Copy it out of this file with this command:

   ```
   python -c "import os,sys,tempfile;t=open(sys.argv[1],encoding='utf-8-sig').read();a=t.rindex('# evidence_helper.py begins');b=t.rindex('# evidence_helper.py ends');p=os.path.join(tempfile.gettempdir(),'evidence_helper.py');open(p,'w',encoding='utf-8').write(t[a:b]);print(p)" PROMPT
   ```

   It prints the path of the saved helper. HELPER stands for that path in double quotes.
2. **Check.** Run `python HELPER check PROMPT`. This step is done when it prints `ready`. Settle each `problem:` line, then check again: install Pillow or pypdfium2 as the line says, or ask the user to unlock the screen, to put a missing file in the resources folder, or whether to replace a screenshot that another post or assignment holds. When the user agrees to replace one, add `--replace` to that job's command.
3. **Take the screenshots.** Tell the user that the helper works the mouse, the keyboard, and the screen for about ten seconds a job, so the mouse and keyboard stay free until your report. Then run `python HELPER take PROMPT N` for each job N, in order. Each run prints `saved ...` or `problem: ...`. After `focus lost`, `page not shown`, or `clipboard busy`, run the job once more; after `screen locked`, once the user has unlocked the screen. Every other problem goes in the report as it is.
4. **Report.** This step is done when each job is saved or has a problem that a second run did not fix. Give the user a table of the jobs: job, screenshot, file, and `saved` or the problem. Under it, say for each problem what the user can do, such as taking that screenshot by hand. For `selection differs` or `page not shown`, open the screen picture the line names and say what it shows. When a `saved` line says that the selection is not checked, open that screenshot and check that exactly the quote is selected. The .md and .txt files stay open in Notepad for the user to look at.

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
