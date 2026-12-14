<!-- Copied from study/shared/assignment/evidence-blocks.md by study/build.py. Edit that file, then run the build again. -->

# Evidence blocks

An **evidence block** under each paragraph of a draft lets the user check every claim before submitting. The user checks a claim by finding the quoted words in the source with Ctrl+F, so every source in every entry gets a location and an exact quote. A location alone ("opening paragraph," "SMALLINT and INT rows") makes the user read the whole part and guess which words support the sentence. An entry that quotes an uploaded file, or that points to a web page, also names its evidence screenshot: a picture of the user's screen with those words selected, which the user takes later on their computer (see "Evidence screenshots").

## What each entry holds

For each sentence, or group of sentences with one idea: the source, the location (page number, or paragraph, section, table, slide, or timestamp), and a direct quote of the smallest part of the source that supports it:
- **A sentence or a longer part** (a paragraph, a section, a list, a slide, or a stretch of a transcript): quote the words that carry the claim, usually one sentence or less. When the claim rests on a longer part, quote the sentence in it that states the claim most directly.
- **A table:** name the table and the row, and quote the row from its first cell to the cell with the fact the sentence uses, in the order the file reads them. Quote every row the sentence uses, each as its own quote.
- **A figure or image:** quote its caption or the words on it.

## Quote rules

- Each source in an entry gets its own location and quote, so an entry that names two sources has two quotes.
- Copy each quote exactly (see "Exact copying" in `language.md`), so Ctrl+F finds it.
- Each quote is one run of words from one page, in reading order, with no words left out, and at most 40 words long. One search then finds it, and one selection covers it in its screenshot.
- Quote only from text the user pasted or uploaded (course material, and files sent for outside sources) or from the full text you fetched from a link. A search snippet or your memory is never a quote.
- If no words in the source support a sentence, the sentence has no support: change it to say what the source says, find a source that says it, or cut it. Every entry has a quote, except under the web page limit below.
- **Web page limit.** Text you fetch from a link (an outside web page, or course material given only as a link) falls under the copyright rules for web content: you may quote each page only once in the whole reply, in under 15 words. This skill cannot change that. Put the quote on the entry where the page matters most; if the assignment text itself quotes the page, that is its one quote. Every other entry for the page gives the URL, an exact location (the heading the page shows plus the paragraph number under it, or the table name and row), and the tag `no quote (web page limit)`. If the user also pasted or uploaded the same material, quote from that copy instead: short quotes from text the user supplied are fine.
- Web sources also give the URL you opened, and the DOI URL when the References entry uses one. The first entry for a web source gives the date exactly as the page shows it, such as `date on page: "Updated March 5, 2024"`, or `date on page: none` for (n.d.), so the user can find it on the page with Ctrl+F.

## Labels and flags

A **label** says where a sentence with no source comes from, and needs no action:
- `[MY EXPERIENCE]`
- `[MY OPINION]`

A **flag** marks something the user must act on before submitting. After a colon, it says in a few words what to fix:
- `[CHECK CITATION: ...]`: a citation detail is missing or unsure;
- `[SOURCE NEEDED: ...]`: no open page supports a claim the assignment cannot drop;
- `[CHECK NUMBER: ...]`: a number not yet verified;
- `[ADD YOUR EXAMPLE: ...]`: where a personal example goes, such as "After S3";
- `[VERIFY]`: an outside source the user has not opened yet;
- `[INVENTED - NEED TO VERIFY]`: a story written as the user's experience at the user's request (see `personal-examples.md`).

A general fact gets no label. It needs an outside source (see `sources.md`), or `[SOURCE NEEDED: ...]` when no open page supports it.

## Format

S1, S2, and so on are the sentence numbers inside the paragraph. Each quote from an uploaded file, and each web page location, ends with its screenshot name (see "Evidence screenshots"):

```
[EVIDENCE]
- S1-S2 (main idea in a few words): Author (Year), p. 12, "exact words that support the claim", screenshot-01.png
- S3 (main idea): Author (Year), p. 14, para. 2, "the sentence of the paragraph that states the claim", screenshot-02.png
- S4 (main idea): Author A (Year), p. 7, "exact words", screenshot-03.png; Author B (Year), p. 20, Table 3, INT row, "INT 4 bytes", screenshot-04.png
- S5 (main idea): Author (Year), Heading Name section, para. 1, URL, "one quote from this page, under 15 words", date on page: "March 5, 2024", screenshot-05.png [VERIFY]
- S6 (main idea): Author (Year), Heading Name section, para. 4, URL, no quote (web page limit), screenshot-06.png
- S7 (main idea): Author (Year), Section Name, "exact words", no screenshot (pasted text) [CHECK CITATION: no page number in the pasted text]
- S8: [MY EXPERIENCE]
- S9: [MY OPINION]
- After S9: [ADD YOUR EXAMPLE: a time your team had to choose between two tools]
```

## Clean text

The user deletes the evidence blocks and submits what is left. So everything outside the blocks is text the user will submit, from the title to the References list.
- Every label, flag, and note sits in the evidence block under its paragraph, on the entry for the sentence it is about. A flag about a References entry, such as a missing date or publisher, goes on the first entry that cites that source.
- A missing detail leaves no gap mark ("p. ?", "XX") in the text. When a page number is missing, the citation is (Author, Year), and the flag goes in the block.
- A paragraph waiting for `[ADD YOUR EXAMPLE]` still reads well before the example is added.
- Each block starts with the line `[EVIDENCE]`, has a blank line before and after it, and holds only its entries, so the user can delete it in one step.
- Deliver one version: the draft with its evidence blocks, and no clean copy. Word counts and language checks cover the text only, never the blocks.

## Sources in the plan

The plan lists every source the draft will cite. The evidence blocks need exact quotes, and a quote needs the source text in the chat: a file the user sends can be quoted in full, but a page that was only fetched gets one short quote. The list also lets the user drop or swap a source before any draft exists. When the draft will cite no source, the plan says so.

1. **Build the list.** Pick the course material the draft will use. If it also needs outside sources (see `sources.md` for when), find them now: search, open the full page, check that it is free, and check that it supports the point. List only sources you have opened. Check that the list meets the minimum number of sources in the rubric or the instructions.
2. **Show it in two parts,** **Course material** and **Outside sources**. For each source give:
   - the full APA 7 reference as it will appear in References, with the DOI URL when the source has a DOI (see `apa7.md`);
   - one line on what the draft uses it for;
   - its status: **In the chat** (pasted or uploaded, so it can be quoted) or **Need file** (a link only, or a page that was only fetched), naming any missing detail such as the year, the DOI, or page numbers.
   An empty part says "None" and why, for example that the assignment allows course material only.
3. **Ask** the user to confirm that they can open every source, and to send the file or text for every source marked **Need file**: a PDF, a .md or .txt file, or pasted text with page numbers. Say that with the file, the evidence blocks quote the exact words, and without it a fetched page gets only one short quote. A file also gets evidence screenshots when the user saves it in their resources folder under the name it was sent with; pasted text gets none.

When the user replies, open each new file and check that it is the listed source (same title, authors, and year) and that it reads clearly (see `resource-check.md`). If a file fails, say so in one line and ask for another copy. If the user cannot open a source, replace it or cut the claim, and show the changed entries again before drafting. A source still marked **Need file** after the reply follows the web page limit. From then on, cite only the listed sources. If the draft cannot work without another source, add it and report it as a change from the plan.

If the user says to write directly, skip the plan. Entries for pages without a file then follow the web page limit.

## Evidence screenshots

An **evidence screenshot** is a picture of the user's whole screen with one quote selected in its source, so the user checks the entry by looking instead of searching. claude.ai cannot reach the user's computer, so you deliver **screenshot prompts**: Markdown files that Claude Code follows on the user's Windows computer, in their resources folder (the folder that holds the course files). For each screenshot, Claude Code opens the file in Foxit Reader (a PDF) or Notepad (a .md or .txt file), or the web page in Chrome, selects or marks the words, and saves the screen as `screenshots\screenshot-NN.png` in the resources folder. `scripts/evidence_screenshots.py` checks every file quote, numbers the screenshots, and writes the prompts.

- **Which entries:** each quote from a PDF, .md, or .txt file the user uploaded, and each web page entry, quoted or not; each one gets its own screenshot. A quote from pasted text gets `no screenshot (pasted text)`, and a quote from any other file gets `no screenshot` with the kind of file, such as `no screenshot (Word file)`.
- **Numbers:** in the order of the entries in the draft, from the first free number: one more than the highest of the last screenshot number the user gave and the screenshot numbers named earlier in this chat, an earlier version of this draft included, or 01 when there is neither. The script assigns them.
- **When:** after the last change to the text and its evidence blocks. First bring each block in line with the final text: each S-number names the right sentence, and each quote still supports it.

1. **Write the manifest,** a JSON file kept outside the folder you deliver from: `name` (the name your SKILL.md gives), `first` (the first free number), and `screenshots`, one item per screenshot in the order of the entries. Each item gives `block` (such as P2), `entry` (its S-numbers), and `cite` (the citation as the entry gives it), then:
   - for a quote from an uploaded file: `file` (the path of the uploaded file), `page` (for a PDF, the page in the file, its first page being 1), and `quote` (exactly as in the entry);
   - for a web page entry: `url`, `place` (the location as the entry gives it), `sentence` (the draft's words that the entry supports), and `quote` when the entry holds the page's one quote.
2. **Run** `python scripts/evidence_screenshots.py manifest.json --out FOLDER`, with FOLDER the folder you deliver from. It prints one line per item: its screenshot name, `no screenshot` with the reason, or a problem. It writes `<name>-screenshots-files.md`, and `<name>-screenshots-web.md` when there are web page entries.
3. **Fix each problem** in the draft and the manifest, and run the script again:
   - `quote not found`: copy the quote again from the file (the line shows the closest text), or fix its location;
   - `not an exact copy`: copy the quote again from the text the line shows;
   - `not one run`, `too long`, `crosses a page break`, or `Markdown marks`: quote a shorter run of words from one page or paragraph that carries the claim;
   - a line that ends `check the entry's location`: fix the page in the entry and in its citation;
   - `missing library`: install it with pip, as the line says.

   This step is done when every problem is fixed, except a quote still not found after you copied it again from the file: its entry gets `no screenshot (quote not found)`.
4. **Write the names** from the last run into the entries: each quote from a file, and each web page location, ends with its screenshot name, or with `no screenshot` and the reason (see "Format").

If the script cannot run in this chat, because code execution is off or a library cannot be installed, deliver without screenshot names or prompts, and say so in one line.

## Before you submit

End the check file of every draft with this list, so nothing unchecked reaches the submission. Give the location of each item (for example, section 2, paragraph 3, S2) so the user finds it fast:
- the evidence screenshots: open a terminal in your resources folder, start Claude Code (with `claude --chrome` for the web pages prompt), and send `Follow` with the full path of each screenshot prompt. Then check that each screenshot shows words that say what its sentence claims. An entry with `no screenshot` is checked in the source itself; for one marked `no screenshot (quote not found)`, find the words with Ctrl+F, and fix the quote or cut the sentence if they are not there;
- each outside source to open (`[VERIFY]`): check that the page opens for free, says what the sentence claims, and shows the date used;
- each entry tagged `no quote (web page limit)`: check the words its screenshot marks, or open the page and find the part by its location. To get quotes for these entries, the user can paste the page text, or save the page as a PDF in the resources folder and upload it, and ask for the evidence again;
- each `[INVENTED - NEED TO VERIFY]` story: keep it only if it matches what really happened, with the details fixed; otherwise replace it or cut it;
- every other open flag, with what to fix: `[CHECK CITATION]`, `[SOURCE NEEDED]`, `[CHECK NUMBER]`, and `[ADD YOUR EXAMPLE]` (with its story ideas, when the plan was skipped);
- for a Markdown assignment document, a reminder to set a hanging indent on each References entry and to give the title and headings their APA 7 format (see `apa7.md`) in the file the user submits;
- the last step: delete every evidence block. When the items above are done, what is left is ready to submit.
