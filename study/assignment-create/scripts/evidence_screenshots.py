# Copied from study/shared/assignment/evidence_screenshots.py by study/build.py. Edit that file, then run the build again.

"""Make evidence screenshots: each quote, highlighted on its page in the user's file.

Usage:
    python evidence_screenshots.py MANIFEST.json --out FOLDER

The manifest lists, block by block, each evidence entry that quotes an
uploaded file:

    {
      "name": "CS2204-Unit5-initial-post",
      "blocks": [
        {"block": "P2", "entries": [
          {"entry": "S1-S2", "file": "/path/to/textbook.pdf", "page": 20,
           "cite": "Dordal (2023), p. 12", "quote": "the quote, exactly as in the entry"}
        ]}
      ]
    }

"page" is optional. It counts the file's own pages, 1 being the first page of
the PDF (or the first slide), whatever number is printed on the page. The
script looks there first, then in the rest of the file. A quote of the form
"first words ... last words" is highlighted from its first words to its last.
Word and PowerPoint files are turned into PDF with LibreOffice first.

For each block with at least one quote found, the script writes
FOLDER/<name>-<block>.png: a crop of the page around each quote, labelled with
the entry and its citation, with the quoted words highlighted. It prints one
line per quote: where it was found, or the reason it has no screenshot
("quote not found", "no searchable text", "file could not be opened").
Exit code: 0 when the manifest was read, 2 for a manifest problem, 3 for a
missing library.
"""

import argparse
import difflib
import json
import re
import shutil
import statistics
import subprocess
import sys
import tempfile
import unicodedata
from pathlib import Path

try:
    import pdfplumber
    from PIL import Image, ImageChops, ImageDraw, ImageFont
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

RESOLUTION = 150           # dots per inch of the page images
HIGHLIGHT = (255, 226, 64)  # highlighter yellow, multiplied over the page
CONTEXT_LINES = 2          # lines shown above and below a quote
MAX_LINES = 16             # a taller highlight shows only its start and its end
EDGE_LINES = 4             # lines kept at each end of a tall highlight
MIN_PIECE = 4              # fewest letters of a quote matched on one side of a page break
SLOW_LIMIT = 80            # files up to this many pages may be searched page by page

ORDERS = ("flow", "spatial")  # reading orders: the file's own order, then line by line
OFFICE = {".doc", ".docx", ".odt", ".rtf", ".ppt", ".pptx", ".odp"}
SLIDES = {".ppt", ".pptx", ".odp"}
PICTURES = {".png", ".jpg", ".jpeg", ".gif", ".bmp", ".tif", ".tiff", ".webp", ".heic"}

NOT_FOUND = "quote not found"
NO_TEXT = "no searchable text"
CANNOT_OPEN = "file could not be opened"

SEPARATOR = re.compile(r"\s+(?:\.\.\.|\u2026)\s+")


def fold(text):
    """Letters and digits only, in one case: the form in which quotes are matched."""
    text = unicodedata.normalize("NFKC", text).casefold()
    return "".join(ch for ch in text if ch.isalnum())


def compact(text):
    """The text without spaces or soft hyphens: the form in which exact copies are compared."""
    text = unicodedata.normalize("NFKC", text)
    return "".join(ch for ch in text if not ch.isspace() and ch != "\u00ad")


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

    def occurrences(self, needle, begin=0):
        """Every (start, end, whole_words) match of a folded needle from begin on."""
        found = []
        start = self.text.find(needle, begin)
        while start != -1:
            end = start + len(needle)
            found.append((start, end, start in self.starts and end in self.ends))
            start = self.text.find(needle, start + 1)
        return found

    def first(self, needle, begin=0):
        """The first match from begin on, preferring one that covers whole words."""
        found = self.occurrences(needle, begin)
        whole = [match for match in found if match[2]]
        return (whole or found or [None])[0]

    def words_in(self, start, end):
        return self.words[self.owner[start]:self.owner[end - 1] + 1]


class Piece:
    """The part of a quote on one page: a range of the page's folded text."""

    def __init__(self, index, page, start, end):
        self.index, self.page, self.start, self.end = index, page, start, end

    def words(self):
        return self.page.words_in(self.start, self.end)


def soffice():
    found = shutil.which("soffice") or shutil.which("libreoffice")
    if found:
        return found
    for folder in ("C:/Program Files/LibreOffice/program", "C:/Program Files (x86)/LibreOffice/program",
                   "/Applications/LibreOffice.app/Contents/MacOS"):
        for name in ("soffice.exe", "soffice"):
            if Path(folder, name).is_file():
                return str(Path(folder, name))
    return None


def to_pdf(path, workdir, number):
    """Turn a Word or PowerPoint file into a PDF. Return (pdf path, None) or (None, problem)."""
    office = soffice()
    if not office:
        return None, "LibreOffice is not installed, so the file could not be turned into a PDF"
    outdir = Path(workdir, f"converted-{number}")
    outdir.mkdir(parents=True, exist_ok=True)
    profile = Path(workdir, "libreoffice-profile").resolve().as_uri()
    command = [office, f"-env:UserInstallation={profile}", "--headless",
               "--convert-to", "pdf", "--outdir", str(outdir), str(path)]
    try:
        subprocess.run(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=180, check=False)
    except (OSError, subprocess.TimeoutExpired) as error:
        return None, f"LibreOffice failed: {error}"
    pdf = outdir / (path.stem + ".pdf")
    if not pdf.is_file():
        return None, "LibreOffice could not turn the file into a PDF"
    return pdf, None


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


class Document:
    """One source file, read as a PDF."""

    def __init__(self, path, workdir, number):
        self.path = Path(path)
        suffix = self.path.suffix.lower()
        self.kind = "slides" if suffix in SLIDES else "word" if suffix in OFFICE else "pdf"
        self.problem = None
        self.pdf = None
        self.count = 0
        self._text, self._images, self._fast, self._labels = {}, {}, None, None
        if not self.path.is_file():
            self.problem = (CANNOT_OPEN, "there is no file at this path")
            return
        if suffix in PICTURES:
            self.problem = (NO_TEXT, "it is a picture, with no text to search")
            return
        self.pdf_path = self.path
        if suffix in OFFICE:
            self.pdf_path, detail = to_pdf(self.path, workdir, number)
            if self.pdf_path is None:
                self.problem = (CANNOT_OPEN, detail)
                return
        try:
            self.pdf = pdfplumber.open(str(self.pdf_path))
            self.count = len(self.pdf.pages)
        except Exception as error:
            self.problem = (CANNOT_OPEN, describe(error))
            self.pdf = None

    def close(self):
        if self.pdf is not None:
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
                    document = pypdfium2.PdfDocument(str(self.pdf_path))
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

    def has_text(self, index=None):
        fast = self.fast_texts()
        if index is not None:
            if fast is not None and index < len(fast):
                return bool(fast[index]) or bool(self.text(index, "flow").text)
            return bool(self.text(index, "flow").text)
        if fast is not None:
            return any(fast)
        return any(self.text(index, "flow").text for index in range(min(self.count, SLOW_LIMIT)))

    def nearby(self, hint, reach):
        if hint is None:
            return []
        return [page for page in range(hint - reach, hint + reach + 1) if 0 <= page < self.count]

    def pages_with(self, prefix, hint, reach):
        """The pages to search for a quote that starts with prefix, nearest the hint first."""
        fast = self.fast_texts()
        if fast is not None:
            pages = [index for index, text in enumerate(fast) if prefix in text]
            if not pages and self.count <= SLOW_LIMIT:
                pages = list(range(self.count))  # the quick text can differ: look everywhere in a short file
        else:
            pages = list(range(self.count)) if self.count <= SLOW_LIMIT else []
        pages = set(pages) | set(self.nearby(hint, reach))
        if hint is None:
            return sorted(pages)
        return sorted(pages, key=lambda page: (abs(page - hint), page))

    def render(self, index):
        if index not in self._images:
            page = self.pdf.pages[index]
            try:
                picture = page.to_image(resolution=RESOLUTION, antialias=True)
            except TypeError:
                picture = page.to_image(resolution=RESOLUTION)
            image = picture.original.convert("RGB")
            bbox = getattr(picture, "bbox", page.bbox)
            scale = getattr(picture, "scale", image.width / float(bbox[2] - bbox[0]))
            self._images[index] = (image, bbox, scale)
        return self._images[index]

    def page_name(self, index):
        if self.kind == "slides":
            return f"slide {index + 1}"
        if self.kind == "word":
            return f"page {index + 1} of the Word file (pages can differ in Word)"
        if self._labels is None:
            self._labels = []
            if pypdf is not None:
                try:
                    self._labels = list(pypdf.PdfReader(str(self.pdf_path)).page_labels)
                except Exception:
                    self._labels = []
        name = f"PDF page {index + 1}"
        if index < len(self._labels) and self._labels[index] not in ("", str(index + 1)):
            name += f" (page label {self._labels[index]})"
        return name


def match_page(page, parts):
    """The tightest match of every part, in order, on one page: (spans, rank), or (None, None)."""
    best, best_rank = None, None
    for start, end, whole in page.occurrences(parts[0]):
        spans, cursor, all_whole = [(start, end)], end, whole
        for part in parts[1:]:
            match = page.first(part, cursor)
            if match is None:
                break
            spans.append(match[:2])
            cursor = match[1]
            all_whole = all_whole and match[2]
        else:
            rank = (not all_whole, cursor - start)
            if best_rank is None or rank < best_rank:
                best, best_rank = spans, rank
    return best, best_rank


def match_across(document, index, order, parts, texts):
    """A match that starts on page index and ends on a later page: (pieces, checks), or None."""
    here = document.text(index, order)
    if len(parts) == 1:
        if index + 1 >= document.count:
            return None
        there = document.text(index + 1, order)
        needle = parts[0]
        for cut in range(len(needle) - MIN_PIECE, MIN_PIECE - 1, -1):
            heads = [match for match in here.occurrences(needle[:cut]) if match[2]]
            if not heads:
                continue
            tails = [match for match in there.occurrences(needle[cut:]) if match[2]]
            if tails:
                head, tail = heads[-1], tails[0]
                pieces = [Piece(index, here, head[0], head[1]), Piece(index + 1, there, tail[0], tail[1])]
                return pieces, [(texts[0], here.words_in(*head[:2]) + there.words_in(*tail[:2]))]
        return None
    heads = here.occurrences(parts[0])
    if not heads:
        return None
    head = ([match for match in heads if match[2]] or heads)[-1]
    for later in range(index + 1, min(index + 4, document.count)):
        there = document.text(later, order)
        tail = there.first(parts[-1])
        if tail is not None and there.text:
            pieces = [Piece(index, here, head[0], len(here.text)), Piece(later, there, 0, tail[1])]
            checks = [(texts[0], here.words_in(*head[:2])), (texts[-1], there.words_in(*tail[:2]))]
            return pieces, checks
    return None


def locate(document, quote, hint):
    """Find a quote in a document: (pieces, checks), or None. Checks pair each quote part with the file's words."""
    texts = [piece.strip() for piece in SEPARATOR.split(quote.strip()) if fold(piece)]
    parts = [fold(text) for text in texts]
    if not parts:
        return None
    for index in document.pages_with(parts[0][:24], hint, 2):
        best = None
        for order in ORDERS:
            spans, rank = match_page(document.text(index, order), parts)
            if spans is not None and (best is None or rank < best[0]):
                best = (rank, order, spans)
        if best is not None:
            page = document.text(index, best[1])
            spans = best[2]
            checks = [(texts[number], page.words_in(*spans[number])) for number in range(len(spans))]
            return [Piece(index, page, spans[0][0], spans[-1][1])], checks
    for index in document.pages_with(parts[0][:12], hint if hint is None else hint - 1, 2):
        for order in ORDERS:
            found = match_across(document, index, order, parts, texts)
            if found:
                return found
    return None


def inexact(checks):
    """The file's words for each quote part that is not a character-for-character copy of them."""
    problems = []
    for text, words in checks:
        wanted = compact(text)
        kept, joined = [], []
        for number, word in enumerate(words):
            piece = compact(word["text"])
            kept.append(piece)
            following = words[number + 1] if number + 1 < len(words) else None
            height = max(word["bottom"] - word["top"], 1)
            if piece.endswith("-") and following and abs(following["top"] - word["top"]) > 0.5 * height:
                piece = piece[:-1]  # a hyphen that only breaks a word at the end of a line
            joined.append(piece)
        if wanted not in "".join(kept) and wanted not in "".join(joined):
            problems.append(" ".join(word["text"] for word in words))
    return problems


def closest(document, quote, hint):
    """The file's text nearest to a quote that was not found: (page index, text), or None."""
    needle = fold(SEPARATOR.split(quote.strip())[0])
    if len(needle) < 8:
        return None
    fast = document.fast_texts()
    if fast is not None:
        def overlap(index):
            matcher = difflib.SequenceMatcher(None, needle, fast[index], autojunk=False)
            return matcher.find_longest_match(0, len(needle), 0, len(fast[index])).size
        pages = sorted(range(len(fast)), key=overlap, reverse=True)[:2]
    else:
        pages = document.nearby(hint, 1)
    best = None
    for index in pages:
        page = document.text(index, "flow")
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


def line_boxes(words):
    """One box per run of words on the same line, as [x0, top, x1, bottom]."""
    boxes = []
    for word in words:
        box = [word["x0"], word["top"], word["x1"], word["bottom"]]
        if boxes:
            last = boxes[-1]
            height = max(last[3] - last[1], box[3] - box[1], 1)
            if abs(box[1] - last[1]) < 0.5 * height and box[0] >= last[0]:
                last[0], last[1] = min(last[0], box[0]), min(last[1], box[1])
                last[2], last[3] = max(last[2], box[2]), max(last[3], box[3])
                continue
        boxes.append(box)
    return boxes


def groups(boxes, line):
    """Line boxes that sit one under another, merged, as [x0, top, x1, bottom]."""
    result = []
    for box in boxes:
        if result:
            last = result[-1]
            below = -0.5 * line <= box[1] - last[3] <= 1.5 * line
            overlap = min(box[2], last[2]) - max(box[0], last[0]) > 0
            if below and overlap:
                last[0], last[1] = min(last[0], box[0]), min(last[1], box[1])
                last[2], last[3] = max(last[2], box[2]), max(last[3], box[3])
                continue
        result.append(list(box))
    return result


def whole_lines(words, top, bottom):
    """Move a band's edges out until they cut through no word, so every line in it shows whole."""
    for _ in range(4):
        moved = False
        for word in words:
            if word["top"] < top < word["bottom"]:
                top, moved = word["top"], True
            if word["top"] < bottom < word["bottom"]:
                bottom, moved = word["bottom"], True
        if not moved:
            break
    return top - 1.5, bottom + 1.5


def columns(words, left, right):
    """The page's text columns as (x0, x1), split at gutters that almost no line crosses."""
    lines = {}
    for word in words:
        lines.setdefault(round(word["top"] / 3), []).append(word)
    width = int(right - left) + 2
    cover = [0] * width
    for line_words in lines.values():
        seen = bytearray(width)
        for word in line_words:
            for x in range(max(int(word["x0"] - left), 0), min(int(word["x1"] - left) + 1, width)):
                seen[x] = 1
        for x in range(width):
            cover[x] += seen[x]
    limit = max(2, int(0.05 * len(lines)))

    def has_text_on_both_sides(gap_start, gap_end):
        on_left = sum(1 for line_words in lines.values() if any(word["x1"] <= left + gap_start + 1 for word in line_words))
        on_right = sum(1 for line_words in lines.values() if any(word["x0"] >= left + gap_end - 1 for word in line_words))
        return on_left >= 3 and on_right >= 3

    result, start, x = [], 0, 0
    while x < width:
        if cover[x] > limit:
            x += 1
            continue
        end = x
        while end < width and cover[end] <= limit:
            end += 1
        # A gutter sits inside the text (not at a margin) and has lines of text on both sides.
        if x > start and end < width and end - x >= 8 and has_text_on_both_sides(x, end):
            result.append((left + start, left + x))
            start = end
        x = end
    result.append((left + start, right))
    return result


def crops(document, piece):
    """The page images for one piece: a list of (image, part), part being "", "start", or "end"."""
    words = piece.page.words
    heights = [word["bottom"] - word["top"] for word in words if word["bottom"] > word["top"]]
    line = (statistics.median(heights) if heights else 10) * 1.3
    left = min(word["x0"] for word in words) - 8
    right = max(word["x1"] for word in words) + 8
    page_columns = columns(words, left, right)
    boxes = line_boxes(piece.words())
    bands = []
    for group in groups(boxes, line):
        touched = [column for column in page_columns
                   if min(column[1], group[2]) > max(column[0], group[0])] or page_columns
        x_left, x_right = min(column[0] for column in touched), max(column[1] for column in touched)
        top, bottom = group[1], group[3]
        last = bands[-1] if bands else None
        if bottom - top > MAX_LINES * line:
            bands.append([top - CONTEXT_LINES * line, top + EDGE_LINES * line, "start", x_left, x_right])
            bands.append([bottom - EDGE_LINES * line, bottom + CONTEXT_LINES * line, "end", x_left, x_right])
        elif last and not last[2] and last[3:] == [x_left, x_right] \
                and last[0] < bottom + CONTEXT_LINES * line and top - CONTEXT_LINES * line < last[1]:
            last[0] = min(last[0], top - CONTEXT_LINES * line)
            last[1] = max(last[1], bottom + CONTEXT_LINES * line)
        else:
            bands.append([top - CONTEXT_LINES * line, bottom + CONTEXT_LINES * line, "", x_left, x_right])

    image, bbox, scale = document.render(piece.index)
    layer = Image.new("RGB", image.size, (255, 255, 255))
    draw = ImageDraw.Draw(layer)
    for x0, top, x1, bottom in boxes:
        draw.rectangle([(x0 - 1.2 - bbox[0]) * scale, (top - 1.2 - bbox[1]) * scale,
                        (x1 + 1.2 - bbox[0]) * scale, (bottom + 1.2 - bbox[1]) * scale], fill=HIGHLIGHT)
    marked = ImageChops.multiply(image, layer)

    result = []
    for top, bottom, part, x_left, x_right in bands:
        inside = [word for word in words if x_left <= (word["x0"] + word["x1"]) / 2 <= x_right]
        top, bottom = whole_lines(inside, top, bottom)
        x0 = max(0, int((x_left - 6 - bbox[0]) * scale))
        x1 = min(image.width, int((x_right + 6 - bbox[0]) * scale) + 1)
        y0 = max(0, int((top - bbox[1]) * scale))
        y1 = min(image.height, int((bottom - bbox[1]) * scale) + 1)
        if y1 > y0 and x1 > x0:
            result.append((marked.crop((x0, y0, x1, y1)), part))
    return result


def load_font(size, bold=False):
    names = ("DejaVuSans-Bold.ttf", "arialbd.ttf", "Arial Bold.ttf") if bold else \
        ("DejaVuSans.ttf", "arial.ttf", "Arial.ttf")
    folders = ("", "/usr/share/fonts/truetype/dejavu/", "/usr/share/fonts/dejavu/", "/usr/share/fonts/TTF/",
               "C:/Windows/Fonts/", "/Library/Fonts/", "/System/Library/Fonts/Supplemental/")
    for folder in folders:
        for name in names:
            try:
                return ImageFont.truetype(folder + name, size)
            except OSError:
                pass
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()


class Sheet:
    """The image for one evidence block: a title, then a label and the crops for each quote."""

    PAD = 18

    def __init__(self, title):
        self.rows = [("title", title)]

    def add(self, kind, value):
        self.rows.append((kind, value))

    def save(self, path):
        fonts = {"title": load_font(22, bold=True), "label": load_font(17, bold=True), "note": load_font(15)}
        colors = {"title": (20, 20, 20), "label": (35, 35, 35), "note": (105, 105, 105)}
        widths = [value.width for kind, value in self.rows if kind == "image"]
        width = max(widths + [760]) + 2 * self.PAD
        measure = ImageDraw.Draw(Image.new("RGB", (1, 1)))
        layout, y = [], self.PAD
        for kind, value in self.rows:
            if kind == "image":
                layout.append((kind, value, y))
                y += value.height + 16
                continue
            font = fonts[kind]
            lines = wrap(value, font, width - 2 * self.PAD, measure)
            height = line_height(font)
            layout.append((kind, (lines, font, height), y))
            y += len(lines) * height + (10 if kind == "title" else 6)
        sheet = Image.new("RGB", (width, y + self.PAD), (255, 255, 255))
        draw = ImageDraw.Draw(sheet)
        for kind, value, top in layout:
            if kind == "image":
                sheet.paste(value, (self.PAD, top))
                draw.rectangle([self.PAD - 1, top - 1, self.PAD + value.width, top + value.height],
                               outline=(190, 190, 190))
                continue
            lines, font, height = value
            for number, text in enumerate(lines):
                draw.text((self.PAD, top + number * height), text, font=font, fill=colors[kind])
        sheet.save(path, optimize=True)


def line_height(font):
    try:
        box = font.getbbox("Ag")
    except AttributeError:
        return 16
    return int((box[3] - box[1]) * 1.45) + 2


def wrap(text, font, width, measure):
    lines, current = [], ""
    for word in text.split():
        trial = f"{current} {word}".strip()
        if current and measure.textlength(trial, font=font) > width:
            lines.append(current)
            current = word
        else:
            current = trial
    return lines + [current] if current else lines or [""]


def safe_name(text):
    return re.sub(r"[^A-Za-z0-9._-]+", "-", str(text)).strip("-") or "evidence"


def block_title(name, block):
    number = re.fullmatch(r"[Pp](\d+)", block)
    return f"{name}: paragraph {number.group(1)}" if number else f"{name}: {block}"


def read_manifest(path):
    """Return (name, blocks) or raise ValueError with the problem."""
    try:
        manifest = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as error:
        raise ValueError(f"cannot read {path}: {error}")
    if not isinstance(manifest, dict) or not manifest.get("name") or not isinstance(manifest.get("blocks"), list):
        raise ValueError('the manifest needs "name" and a list of "blocks"')
    for number, block in enumerate(manifest["blocks"], 1):
        if not isinstance(block, dict) or not block.get("block") or not isinstance(block.get("entries"), list):
            raise ValueError(f'block {number} needs "block" and a list of "entries"')
        for entry in block["entries"]:
            missing = [key for key in ("entry", "file", "quote") if not isinstance(entry, dict) or not entry.get(key)]
            if missing:
                raise ValueError(f'an entry in block {block["block"]} has no {", ".join(missing)}')
            page = entry.get("page")
            if page is not None and (not str(page).isdigit() or int(page) < 1):
                raise ValueError(f'entry {entry["entry"]} in block {block["block"]}: "page" must be a number from 1')
    return safe_name(manifest["name"]), manifest["blocks"]


def strip_marks(quote):
    quote = quote.strip()
    if len(quote) >= 2 and quote[0] in "\"\u201c" and quote[-1] in "\"\u201d":
        quote = quote[1:-1].strip()
    return quote


def main(argv=None):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description="Make evidence screenshots from a manifest.")
    parser.add_argument("manifest", help="the JSON manifest")
    parser.add_argument("--out", required=True, help="the folder for the images")
    args = parser.parse_args(argv)
    try:
        name, blocks = read_manifest(args.manifest)
    except ValueError as error:
        print(f"manifest problem: {error}")
        return 2
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    documents, written, found, total = {}, [], 0, 0
    with tempfile.TemporaryDirectory() as workdir:
        for block in blocks:
            block_id = safe_name(block["block"])
            sheet, shown = Sheet(block_title(name, block_id)), 0
            for entry in block["entries"]:
                total += 1
                tag = f"{block_id} {entry['entry']}"
                path = str(entry["file"])
                if path not in documents:
                    documents[path] = Document(path, workdir, len(documents))
                document = documents[path]
                file_name = Path(path).name
                if document.problem:
                    reason, detail = document.problem
                    print(f"{tag}: {reason}: {file_name} ({detail})")
                    continue
                hint = int(entry["page"]) - 1 if entry.get("page") is not None else None
                quote = strip_marks(str(entry["quote"]))
                result = locate(document, quote, hint)
                if result is None:
                    if not document.has_text() or (hint is not None and 0 <= hint < document.count
                                                   and not document.has_text(hint)):
                        print(f"{tag}: {NO_TEXT}: {file_name} (a scanned page or a picture)")
                        continue
                    near = closest(document, quote, hint)
                    where = f' Closest text, on {document.page_name(near[0])}: "{near[1]}"' if near else ""
                    print(f"{tag}: {NOT_FOUND} in {file_name}.{where}")
                    continue
                pieces, checks = result
                found += 1
                places = " and ".join(document.page_name(piece.index) for piece in pieces)
                moved = ""
                if hint is not None and pieces[0].index != hint and (len(pieces) == 1 or pieces[1].index != hint):
                    moved = f", not on page {hint + 1} as the manifest gives"
                print(f"{tag}: found in {file_name}, {places}{moved}")
                for words in inexact(checks):
                    print(f'{tag}: not an exact copy. The file reads: "{words}"')
                label = "  |  ".join(part for part in (str(entry["entry"]), str(entry.get("cite") or ""),
                                                       document.page_name(pieces[0].index)) if part)
                sheet.add("label", label)
                for number, piece in enumerate(pieces):
                    if number:
                        sheet.add("note", f"{entry['entry']}, continued on {document.page_name(piece.index)}")
                    for image, part in crops(document, piece):
                        if part == "end":
                            sheet.add("note", "(lines left out)  ...  the quoted part ends here:")
                        sheet.add("image", image)
                        shown += 1
            if shown:
                target = out / f"{name}-{block_id}.png"
                sheet.save(target)
                written.append(target.name)
        for document in documents.values():
            document.close()

    print(f"Found {found} of {total} quotes.")
    if written:
        print(f"Wrote {len(written)} images to {out}: {', '.join(written)}")
    else:
        print("Wrote no images.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
