# Copied from study/shared/assignment/evidence_screenshots.py by study/build.py. Edit that file, then run the build again.

"""Check the evidence quotes, number the evidence screenshots, and write the screenshot prompts.

Usage:
    python evidence_screenshots.py MANIFEST.json --out FOLDER

The manifest lists, in the order of the draft, each screenshot the evidence entries need:

    {
      "name": "CS2204-Unit5-initial-post",
      "first": 1,
      "screenshots": [
        {"block": "P2", "entry": "S1-S2", "cite": "Dordal (2023), p. 12",
         "file": "/mnt/user-data/uploads/textbook.pdf", "page": 20,
         "quote": "the quote, exactly as in the entry"},
        {"block": "P3", "entry": "S5", "cite": "Lee (2024)",
         "url": "https://example.org/page", "place": "Caching section, para. 2",
         "sentence": "the draft's sentence that the entry supports",
         "quote": "the page's one quote, when this entry holds it"}
      ]
    }

A file item quotes a PDF, .md, or .txt file the user uploaded; "page" is the page in
the PDF, its first page being 1, when you know it. A web item points to a page by its
place. "first" is the number of the first screenshot (1 when left out).

Each file quote must be found in its file, copied exactly, one run of words on one
page, and at most 40 words long. The script prints one line per item: the screenshot
it gets, or why it gets none. It numbers the screenshots in order, skipping each item
with a problem, and writes the screenshot prompts to FOLDER:
<name>-screenshots-files.md for the files and <name>-screenshots-web.md for the web
pages. Exit code: 0 when the manifest was read, 2 for a manifest problem, 3 for a
missing library.
"""

import argparse
import difflib
import json
import re
import sys
import unicodedata
from pathlib import Path

try:
    import pdfplumber
except ImportError as error:
    print(f"missing library: {error.name}. Install it with: pip install pdfplumber")
    sys.exit(3)

try:
    import pypdfium2
except ImportError:
    pypdfium2 = None

try:
    import pypdf
except ImportError:
    pypdf = None

HERE = Path(__file__).resolve().parent
MAX_WORDS = 40             # a quote is at most a short paragraph
MIN_PIECE = 4              # fewest letters of a quote matched on one side of a page break
SLOW_LIMIT = 80            # files up to this many pages may be searched page by page
ORDERS = ("flow", "spatial")  # reading orders: the file's own order, then line by line
TEXT_FILES = {".md", ".txt"}
KINDS = {".doc": "Word file", ".docx": "Word file", ".odt": "Word file", ".rtf": "Word file",
         ".ppt": "PowerPoint file", ".pptx": "PowerPoint file", ".odp": "PowerPoint file",
         ".png": "picture", ".jpg": "picture", ".jpeg": "picture", ".gif": "picture", ".webp": "picture",
         ".heic": "picture", ".bmp": "picture", ".tif": "picture", ".tiff": "picture"}
SEPARATOR = re.compile(r"\s(?:\.\.\.|\u2026)\s|\s\[\.\.\.\]\s")
# Marks that Notepad's formatted view of a .md file hides or turns into layout.
MARKDOWN = re.compile(r"[*`]|\]\(|<[A-Za-z/]|(?<!\w)_|_(?!\w)|\n[ \t]*(?:#|>|[-+] |\d+[.)] |\n)")

NOT_FOUND = "quote not found"
NO_TEXT = "no searchable text"
CANNOT_OPEN = "file could not be opened"


class Problem(Exception):
    """A quote to fix: (kind, detail)."""

    def __init__(self, kind, detail):
        super().__init__(f"{kind}: {detail}")
        self.kind, self.detail = kind, detail


class NoShot(Exception):
    """An item that gets no screenshot however the quote is fixed: (reason, detail)."""

    def __init__(self, reason, detail):
        super().__init__(f"{reason}: {detail}")
        self.reason, self.detail = reason, detail


def fold(text):
    """Letters and digits only, in one case: the form in which quotes are matched."""
    text = unicodedata.normalize("NFKC", text).casefold()
    return "".join(ch for ch in text if ch.isalnum())


def compact(text):
    """The text without spaces or soft hyphens: the form in which exact copies are compared."""
    text = unicodedata.normalize("NFKC", text)
    return "".join(ch for ch in text if not ch.isspace() and ch != "\u00ad")


# --- PDF files ------------------------------------------------------------------

class PageText:
    """One page's words in one reading order, and their folded text."""

    def __init__(self, words):
        self.words = words
        chars, self.owner, self.starts, self.ends = [], [], set(), set()
        for index, word in enumerate(words):
            folded = fold(word["text"])
            if folded:
                self.starts.add(len(chars))
                chars.extend(folded)
                self.owner.extend([index] * len(folded))
                self.ends.add(len(chars))
        self.text = "".join(chars)

    def occurrences(self, needle):
        """Every (start, end, whole_words) match of a folded needle."""
        found, start = [], self.text.find(needle)
        while start != -1:
            end = start + len(needle)
            found.append((start, end, start in self.starts and end in self.ends))
            start = self.text.find(needle, start + 1)
        return found

    def words_in(self, start, end):
        return self.words[self.owner[start]:self.owner[end - 1] + 1]


def describe(error):
    """A short reason for an error that stopped a file from opening."""
    chain, current = [], error
    while current is not None and len(chain) < 5:
        chain.append(current)
        inner = current.args[0] if current.args and isinstance(current.args[0], BaseException) else None
        current = inner or current.__cause__ or current.__context__
    if any("password" in f"{type(item).__name__} {item}".lower() for item in chain):
        return "it is locked with a password"
    text = next((str(item) for item in chain if str(item)), "")
    return f"{type(error).__name__}: {text}" if text else type(error).__name__


class PdfFile:
    """One uploaded PDF."""

    def __init__(self, path):
        self.path = Path(path)
        self.pdf, self.count = None, 0
        self._text, self._fast, self._labels = {}, None, None
        try:
            self.pdf = pdfplumber.open(str(self.path))
            self.count = len(self.pdf.pages)
        except Exception as error:
            raise NoShot(CANNOT_OPEN, f"{self.path.name} ({describe(error)})")

    def close(self):
        self.pdf.close()

    def text(self, index, order):
        key = (index, order)
        if key not in self._text:
            try:
                words = self.pdf.pages[index].extract_words(use_text_flow=(order == "flow"))
            except Exception:
                words = []
            self._text[key] = PageText(words)
        return self._text[key]

    def fast_texts(self):
        """The folded text of every page, read quickly, or None when it cannot be read this way."""
        if self._fast is None:
            self._fast = []
            if pypdfium2 is not None:
                try:
                    document = pypdfium2.PdfDocument(str(self.path))
                    for index in range(len(document)):
                        page = document[index]
                        textpage = page.get_textpage()
                        self._fast.append(fold(textpage.get_text_range()))
                        textpage.close()
                        page.close()
                    document.close()
                except Exception:
                    self._fast = []
        return self._fast or None

    def has_text(self):
        fast = self.fast_texts()
        if fast is not None:
            return any(fast)
        return any(self.text(index, "flow").text for index in range(min(self.count, SLOW_LIMIT)))

    def pages_with(self, prefix, hint):
        """The pages to search for a quote that starts with prefix, nearest the hint first."""
        fast = self.fast_texts()
        if fast is not None:
            pages = {index for index, text in enumerate(fast) if prefix in text}
            if not pages and self.count <= SLOW_LIMIT:
                pages = set(range(self.count))  # the quick text can differ: look everywhere in a short file
        else:
            pages = set(range(self.count)) if self.count <= SLOW_LIMIT else set()
        if hint is not None:
            pages |= {page for page in range(hint - 2, hint + 3) if 0 <= page < self.count}
            return sorted(pages, key=lambda page: (abs(page - hint), page))
        return sorted(pages)

    def label(self, index):
        """The page number printed on the page, when the PDF gives one that differs from its place."""
        if self._labels is None:
            self._labels = []
            if pypdf is not None:
                try:
                    self._labels = list(pypdf.PdfReader(str(self.path)).page_labels)
                except Exception:
                    self._labels = []
        if index < len(self._labels) and self._labels[index] not in ("", str(index + 1)):
            return self._labels[index]
        return None

    def page_name(self, index):
        label = self.label(index)
        return f"PDF page {index + 1}" + (f" (page label {label})" if label else "")

    def locate(self, quote, hint):
        """The quote's page and words: (index, words), or None. A quote across a page break is a Problem."""
        needle = fold(quote)
        for index in self.pages_with(needle[:24], hint):
            best = None
            for order in ORDERS:
                page = self.text(index, order)
                for start, end, whole in page.occurrences(needle):
                    if best is None or (whole and not best[0]):
                        best = (whole, page.words_in(start, end))
            if best is not None:
                return index, best[1]
        for index in self.pages_with(needle[:12], None if hint is None else hint - 1):
            if index + 1 < self.count and self.across(index, needle):
                raise Problem("crosses a page break", f"the quote runs from {self.page_name(index)} onto the "
                              "next page; quote words from one page")
        return None

    def across(self, index, needle):
        here, there = self.text(index, "flow"), self.text(index + 1, "flow")
        for cut in range(len(needle) - MIN_PIECE, MIN_PIECE - 1, -1):
            if any(match[2] for match in here.occurrences(needle[:cut])) and \
                    any(match[2] for match in there.occurrences(needle[cut:])):
                return True
        return False

    def closest(self, quote, hint):
        """The file's text nearest to a quote that was not found: (page index, text), or None."""
        needle = fold(quote)
        if len(needle) < 8:
            return None
        fast = self.fast_texts()
        if fast is not None:
            def overlap(index):
                matcher = difflib.SequenceMatcher(None, needle, fast[index], autojunk=False)
                return matcher.find_longest_match(0, len(needle), 0, len(fast[index])).size
            pages = sorted(range(len(fast)), key=overlap, reverse=True)[:2]
        else:
            pages = [page for page in range((hint or 0) - 1, (hint or 0) + 2) if 0 <= page < self.count]
        best = None
        for index in pages:
            page = self.text(index, "flow")
            if not page.text:
                continue
            matcher = difflib.SequenceMatcher(None, needle, page.text, autojunk=False)
            match = matcher.find_longest_match(0, len(needle), 0, len(page.text))
            if best is None or match.size > best[0]:
                best = (match.size, index, page, match.b)
        if best is None or best[0] < 8:
            return None
        size, index, page, start = best
        first = max(page.owner[start] - 4, 0)
        last = min(page.owner[start + size - 1] + 12, len(page.words) - 1)
        return index, " ".join(word["text"] for word in page.words[first:last + 1])


def inexact(quote, words):
    """The file's words, when the quote is not a character-for-character copy of them; else None."""
    wanted = compact(quote)
    kept, joined = [], []
    for number, word in enumerate(words):
        piece = compact(word["text"])
        kept.append(piece)
        following = words[number + 1] if number + 1 < len(words) else None
        height = max(word["bottom"] - word["top"], 1)
        if piece.endswith("-") and following and abs(following["top"] - word["top"]) > 0.5 * height:
            piece = piece[:-1]  # a hyphen that only breaks a word at the end of a line
        joined.append(piece)
    if wanted in "".join(kept) or wanted in "".join(joined):
        return None
    return " ".join(word["text"] for word in words)


def check_pdf(pdf, quote, page):
    """Where a PDF holds the quote: (where, page, note). Raise Problem or NoShot."""
    hint = page - 1 if page else None
    found = pdf.locate(quote, hint)
    if found is None:
        if not pdf.has_text():
            raise NoShot(NO_TEXT, f"{pdf.path.name} is a scan or a picture")
        near = pdf.closest(quote, hint)
        where = f' Closest text, on {pdf.page_name(near[0])}: "{near[1]}"' if near else ""
        raise Problem(NOT_FOUND, f"in {pdf.path.name}.{where}")
    index, words = found
    reads = inexact(quote, words)
    if reads:
        raise Problem("not an exact copy", f'{pdf.path.name}, {pdf.page_name(index)}, reads: "{reads}"')
    note = pdf.page_name(index)
    if hint is not None and index != hint:
        note += f", not page {page} as the manifest gives: check the entry's location"
    return index + 1, note


# --- .md and .txt files -----------------------------------------------------------

def read_text(path):
    raw = Path(path).read_bytes()
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16")
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return raw.decode("cp1252", errors="replace")


def folded_span(text, quote):
    """The text's words that match the quote once folded, or None."""
    chars, owner = [], []
    for index, ch in enumerate(text):
        for folded in fold(ch):
            chars.append(folded)
            owner.append(index)
    needle = fold(quote)
    start = "".join(chars).find(needle) if needle else -1
    if start == -1:
        return None
    return text[owner[start]:owner[start + len(needle) - 1] + 1]


def closest_text(text, quote):
    words, wanted = text.split(), quote.split()
    head = " ".join(wanted[:8]).casefold()
    best, best_score = None, 0.0
    for start in range(0, len(words), max(1, len(wanted) // 3)):
        window = " ".join(words[start:start + len(wanted)])
        score = difflib.SequenceMatcher(None, head, window[:len(head) + 20].casefold()).ratio()
        if score > best_score:
            best, best_score = window, score
    return best if best_score >= 0.5 else None


def markdown_marks(path, span):
    """Stop a .md quote whose words hold marks that Notepad's formatted view hides or lays out."""
    mark = MARKDOWN.search(span) if Path(path).suffix.lower() == ".md" else None
    if mark:
        shown = mark.group(0).replace("\n", "a line break and ").strip()
        raise Problem("Markdown marks", f'the file\'s words hold "{shown}", which Notepad shows differently; '
                                        "quote words from one paragraph, without Markdown marks")


def check_text(path, quote):
    """Where a .md or .txt file holds the quote: (line, note). Raise Problem."""
    text = read_text(path)
    name = Path(path).name
    match = re.search(r"\s+".join(re.escape(word) for word in quote.split()), text)
    if not match:
        reads = folded_span(text, quote)
        if reads:
            markdown_marks(path, reads)
            raise Problem("not an exact copy", f'{name} reads: "{" ".join(reads.split())}"')
        near = closest_text(text, quote)
        raise Problem(NOT_FOUND, f"in {name}." + (f' Closest text: "{near}"' if near else ""))
    markdown_marks(path, match.group(0))
    line = text.count("\n", 0, match.start()) + 1
    return line, f"line {line}"


# --- the manifest and the prompts -----------------------------------------------

def read_manifest(path):
    """Return (name, first, items) or raise ValueError with the problem."""
    try:
        manifest = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as error:
        raise ValueError(f"cannot read {path}: {error}")
    if not isinstance(manifest, dict) or not manifest.get("name") or not isinstance(manifest.get("screenshots"), list):
        raise ValueError('the manifest needs "name" and a list of "screenshots"')
    first = manifest.get("first", 1)
    if not isinstance(first, int) or first < 1:
        raise ValueError('"first" must be a whole number from 1')
    for number, item in enumerate(manifest["screenshots"], 1):
        if not isinstance(item, dict) or not item.get("block") or not item.get("entry"):
            raise ValueError(f'item {number} needs "block" and "entry"')
        if bool(item.get("file")) == bool(item.get("url")):
            raise ValueError(f'item {number} needs "file" or "url", not both')
        if item.get("file") and not str(item.get("quote") or "").strip():
            raise ValueError(f'item {number} quotes a file, so it needs "quote"')
        if item.get("url") and not (item.get("place") and item.get("sentence")):
            raise ValueError(f'item {number} is a web page, so it needs "place" and "sentence"')
        page = item.get("page")
        if page is not None and (not str(page).isdigit() or int(page) < 1):
            raise ValueError(f'item {number}: "page" must be a number from 1')
    return re.sub(r"[^A-Za-z0-9._-]+", "-", str(manifest["name"])).strip("-"), first, manifest["screenshots"]


def strip_marks(quote):
    quote = " ".join(str(quote).split())
    if len(quote) >= 2 and quote[0] in "\"\u201c" and quote[-1] in "\"\u201d":
        quote = quote[1:-1].strip()
    return quote


def shared(name):
    """A file the build copies beside this script or into references/, without its copy line."""
    for path in (HERE.parent / "references" / name, HERE / name):
        if path.is_file():
            text = path.read_text(encoding="utf-8")
            return re.sub(r"\A(?:<!-- Copied from [^\n]*-->|# Copied from [^\n]*)\n\n", "", text)
    raise FileNotFoundError(f"{name} is missing: it ships with the skill")


def cell(text):
    return str(text).replace("|", "\\|").replace("\n", " ")


def begins(quote, words=8):
    parts = quote.split()
    return " ".join(parts[:words]) + (" ..." if len(parts) > words else "")


def write_prompt(template, name, jobs, table, out):
    """Fill a prompt template, or remove an old prompt file when there are no jobs for it."""
    path = out / f"{name}-screenshots-{template}.md"
    if not jobs:
        if path.exists():
            path.unlink()
        return None
    values = {
        "name": name,
        "table": table,
        "jobs": json.dumps({"set": name, "jobs": jobs}, indent=2, ensure_ascii=False),
        "helper": shared("evidence_helper.py").rstrip("\n"),
    }
    text = re.sub(r"\{\{(\w+)\}\}", lambda match: values[match.group(1)], shared(f"screenshot-prompt-{template}.md"))
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
    return path


def main(argv=None):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description="Check evidence quotes and write the screenshot prompts.")
    parser.add_argument("manifest", help="the JSON manifest")
    parser.add_argument("--out", required=True, help="the folder for the screenshot prompts")
    args = parser.parse_args(argv)
    try:
        name, number, items = read_manifest(args.manifest)
    except ValueError as error:
        print(f"manifest problem: {error}")
        return 2
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    pdfs, files, web, problems, first = {}, [], [], 0, number
    file_rows = ["| Job | Screenshot | Entry | File | Where | Quote begins |", "|---|---|---|---|---|---|"]
    web_rows = ["| Job | Screenshot | Entry | Web page | Place | Sentence |", "|---|---|---|---|---|---|"]
    for item in items:
        tag = f"{item['block']} {item['entry']}"
        shot = f"screenshot-{number:02d}.png"
        job = {"number": number, "screenshot": shot, "block": item["block"], "entry": item["entry"],
               "cite": item.get("cite", "")}
        if item.get("url"):
            job.update(url=item["url"], place=item["place"], sentence=" ".join(str(item["sentence"]).split()))
            if item.get("quote"):
                job["quote"] = strip_marks(item["quote"])
            web.append(job)
            web_rows.append(f"| {number} | {shot} | {cell(tag)} | {cell(item['url'])} | {cell(item['place'])} "
                            f"| {cell(job['sentence'])} |")
            print(f"{tag}: {shot}: web page {item['url']}")
            number += 1
            continue
        path = Path(item["file"])
        quote = strip_marks(item["quote"])
        suffix = path.suffix.lower()
        try:
            if suffix != ".pdf" and suffix not in TEXT_FILES:
                raise NoShot(KINDS.get(suffix, f"{suffix or 'unknown'} file"),
                             f"{path.name} is not a PDF, .md, or .txt file")
            if not path.is_file():
                raise NoShot(CANNOT_OPEN, f"there is no file at {path}")
            if SEPARATOR.search(f" {quote} "):
                raise Problem("not one run", "the quote has ... in it; quote one run of words that one "
                                             "selection covers")
            if len(quote.split()) > MAX_WORDS:
                raise Problem("too long", f"the quote has {len(quote.split())} words; quote the part that "
                                          f"carries the claim, at most {MAX_WORDS} words")
            if suffix == ".pdf":
                if str(path) not in pdfs:
                    pdfs[str(path)] = PdfFile(path)
                page, note = check_pdf(pdfs[str(path)], quote, int(item["page"]) if item.get("page") else None)
                job.update(file=path.name, page=page, quote=quote)
                where = f"p. {page}"
            else:
                line, note = check_text(path, quote)
                job.update(file=path.name, line=line, quote=quote)
                where = f"line {line}"
        except Problem as problem:
            problems += 1
            print(f"{tag}: problem: {problem.kind}: {problem.detail}")
            continue
        except NoShot as reason:
            print(f"{tag}: no screenshot ({reason.reason}): {reason.detail}")
            continue
        files.append(job)
        file_rows.append(f"| {number} | {shot} | {cell(tag)} | {cell(path.name)} | {where} | {cell(begins(quote))} |")
        print(f"{tag}: {shot}: {path.name}, {note}")
        number += 1
    for pdf in pdfs.values():
        pdf.close()

    if number > first:
        print(f"Screenshots: screenshot-{first:02d}.png to screenshot-{number - 1:02d}.png.")
    else:
        print("No screenshots.")
    if problems:
        print(f"Problems: {problems}. Fix each one in the draft and the manifest, then run the script again.")
    written = [write_prompt("files", name, files, "\n".join(file_rows), out),
               write_prompt("web", name, web, "\n".join(web_rows), out)]
    for path, jobs in zip(written, (files, web)):
        if path:
            print(f"Wrote {path} ({len(jobs)} jobs).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
