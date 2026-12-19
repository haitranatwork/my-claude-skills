# Copied from study/shared/assignment/evidence_helper.py by study/build.py. Edit that file, then run the build again.

"""Take evidence screenshots on Windows: open a source, select one quote, and capture the full screen.

Claude Code runs this on the user's computer while it follows a screenshot prompt. It runs
in the user's resources folder (the folder with the course files) and saves each screenshot
as screenshots\\screenshot-NN.png there. The prompt's jobs block lists the screenshots; N is
a job's number.

Usage:
    python evidence_helper.py check PROMPT
    python evidence_helper.py take PROMPT N [--replace]
    python evidence_helper.py shot PROMPT N --title TEXT [--replace]

check   Checks this computer and the jobs: an unlocked screen, Pillow, Chrome and pypdfium2
        for PDF files, Notepad for .md and .txt files, each job's file in this folder, and
        screenshots that another post or assignment already holds. Prints "ready" when every
        job can run.
take    A file job. A PDF: finds the quote in the file, opens the file in a new Chrome window
        at the quote's page, zoomed so the whole page shows, selects the quote with the mouse,
        checks the selection by copying it, saves the full screen, and closes the window.
        A .md or .txt file: unblocks it, opens it in Notepad, searches for the quote, selects
        it, checks the selection by copying it, and saves the full screen.
shot    A web job. Maximizes the Chrome window whose title contains TEXT and saves the full
        screen. Mark the words in the page first.

It prints "saved ..." or "problem: ...". A screenshot that another post or assignment holds
is kept unless --replace is given. Exit code: 0 saved or ready, 1 a problem with this job,
2 a problem with the computer or the prompt.
"""

import argparse
import ctypes
import difflib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unicodedata
from pathlib import Path

if sys.platform != "win32":
    print("problem: this helper runs on Windows only")
    sys.exit(2)

import ctypes.wintypes as wt  # noqa: E402  (Windows only)
import winreg  # noqa: E402

try:
    from PIL import ImageChops, ImageGrab, Image, PngImagePlugin
except ImportError:
    Image = None

try:
    import pypdfium2
    import pypdfium2.raw as pdfium
except ImportError:
    pypdfium2 = None

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

# Per-monitor DPI awareness, so window rectangles, screen pixels, and the mouse use the same units.
try:
    user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
except (AttributeError, OSError):
    user32.SetProcessDPIAware()

CHROME = {"chrome.exe"}
NOTEPAD = {"notepad.exe"}
BROWSERS = {"chrome.exe", "msedge.exe"}
TEXT_FILES = {".md", ".txt"}
SET_KEY = "Evidence-Set"        # PNG text field: the post or assignment a screenshot belongs to
SEARCH_LIMIT = 120              # characters put in Notepad's find box, which keeps 127
PAGE_WAIT = 60                  # seconds Chrome may take to open a long PDF and draw the page
EDGE_TOLERANCE = 4              # how far a screen pixel may be from the color of the page's edge
COPY_ALLOWED = 0x10             # the bit of a PDF's permissions that lets Chrome copy its text
SENTINEL = "\u2063evidence-helper\u2063"


class Problem(Exception):
    """A job that cannot be done: (kind, detail)."""

    def __init__(self, kind, detail):
        super().__init__(f"{kind}: {detail}")
        self.kind, self.detail = kind, detail


# --- Windows API --------------------------------------------------------------

WNDENUMPROC = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", wt.WORD), ("wScan", wt.WORD), ("dwFlags", wt.DWORD),
                ("time", wt.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", wt.LONG), ("dy", wt.LONG), ("mouseData", wt.DWORD), ("dwFlags", wt.DWORD),
                ("time", wt.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class INPUTUNION(ctypes.Union):
    _fields_ = [("ki", KEYBDINPUT), ("mi", MOUSEINPUT), ("padding", ctypes.c_byte * 32)]


class INPUT(ctypes.Structure):
    _fields_ = [("type", wt.DWORD), ("u", INPUTUNION)]


class MONITORINFO(ctypes.Structure):
    _fields_ = [("cbSize", wt.DWORD), ("rcMonitor", wt.RECT), ("rcWork", wt.RECT), ("dwFlags", wt.DWORD)]


def prototype(function, restype, *argtypes):
    function.restype = restype
    function.argtypes = list(argtypes)


prototype(user32.EnumWindows, wt.BOOL, WNDENUMPROC, wt.LPARAM)
prototype(user32.GetWindowTextLengthW, ctypes.c_int, wt.HWND)
prototype(user32.GetWindowTextW, ctypes.c_int, wt.HWND, wt.LPWSTR, ctypes.c_int)
prototype(user32.GetClassNameW, ctypes.c_int, wt.HWND, wt.LPWSTR, ctypes.c_int)
prototype(user32.IsWindowVisible, wt.BOOL, wt.HWND)
prototype(user32.IsIconic, wt.BOOL, wt.HWND)
prototype(user32.GetWindowThreadProcessId, wt.DWORD, wt.HWND, ctypes.POINTER(wt.DWORD))
prototype(user32.GetForegroundWindow, wt.HWND)
prototype(user32.SetForegroundWindow, wt.BOOL, wt.HWND)
prototype(user32.BringWindowToTop, wt.BOOL, wt.HWND)
prototype(user32.ShowWindow, wt.BOOL, wt.HWND, ctypes.c_int)
prototype(user32.GetWindowRect, wt.BOOL, wt.HWND, ctypes.POINTER(wt.RECT))
prototype(user32.PostMessageW, wt.BOOL, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)
prototype(user32.SendInput, wt.UINT, wt.UINT, ctypes.POINTER(INPUT), ctypes.c_int)
prototype(user32.MapVirtualKeyW, wt.UINT, wt.UINT, wt.UINT)
prototype(user32.SetCursorPos, wt.BOOL, ctypes.c_int, ctypes.c_int)
prototype(user32.OpenClipboard, wt.BOOL, wt.HWND)
prototype(user32.CloseClipboard, wt.BOOL)
prototype(user32.EmptyClipboard, wt.BOOL)
prototype(user32.IsClipboardFormatAvailable, wt.BOOL, wt.UINT)
prototype(user32.GetClipboardData, ctypes.c_void_p, wt.UINT)
prototype(user32.SetClipboardData, ctypes.c_void_p, wt.UINT, ctypes.c_void_p)
prototype(user32.OpenInputDesktop, wt.HANDLE, wt.DWORD, wt.BOOL, wt.DWORD)
prototype(user32.CloseDesktop, wt.BOOL, wt.HANDLE)
prototype(user32.MonitorFromWindow, wt.HANDLE, wt.HWND, wt.DWORD)
prototype(user32.GetMonitorInfoW, wt.BOOL, wt.HANDLE, ctypes.POINTER(MONITORINFO))
prototype(kernel32.OpenProcess, wt.HANDLE, wt.DWORD, wt.BOOL, wt.DWORD)
prototype(kernel32.QueryFullProcessImageNameW, wt.BOOL, wt.HANDLE, wt.DWORD, wt.LPWSTR, ctypes.POINTER(wt.DWORD))
prototype(kernel32.CloseHandle, wt.BOOL, wt.HANDLE)
prototype(kernel32.GlobalAlloc, ctypes.c_void_p, wt.UINT, ctypes.c_size_t)
prototype(kernel32.GlobalLock, ctypes.c_void_p, ctypes.c_void_p)
prototype(kernel32.GlobalUnlock, wt.BOOL, ctypes.c_void_p)
prototype(kernel32.GlobalFree, ctypes.c_void_p, ctypes.c_void_p)

WM_CLOSE = 0x0010
CF_UNICODETEXT = 13
INPUT_MOUSE, INPUT_KEYBOARD = 0, 1
KEYEVENTF_EXTENDEDKEY, KEYEVENTF_KEYUP = 0x0001, 0x0002
MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP = 0x0002, 0x0004
SW_RESTORE, SW_MAXIMIZE = 9, 3

KEYS = {"ctrl": 0x11, "shift": 0x10, "alt": 0x12, "enter": 0x0D, "esc": 0x1B, "home": 0x24,
        "end": 0x23, "right": 0x27, "left": 0x25, "pageup": 0x21, "pagedown": 0x22}
EXTENDED = {0x21, 0x22, 0x23, 0x24, 0x25, 0x26, 0x27, 0x28, 0x2D, 0x2E}


# --- windows ------------------------------------------------------------------

def window_text(hwnd):
    length = user32.GetWindowTextLengthW(hwnd)
    buffer = ctypes.create_unicode_buffer(length + 1)
    user32.GetWindowTextW(hwnd, buffer, length + 1)
    return buffer.value


def class_name(hwnd):
    buffer = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(hwnd, buffer, 256)
    return buffer.value


def rect_of(hwnd):
    rect = wt.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(rect))
    return rect


def process_name(hwnd):
    pid = wt.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    handle = kernel32.OpenProcess(0x1000, False, pid.value)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        return ""
    try:
        size = wt.DWORD(1024)
        buffer = ctypes.create_unicode_buffer(1024)
        if kernel32.QueryFullProcessImageNameW(handle, 0, buffer, ctypes.byref(size)):
            return os.path.basename(buffer.value).lower()
        return ""
    finally:
        kernel32.CloseHandle(handle)


def top_windows(processes):
    """The visible top-level windows of these processes, front to back."""
    found = []

    def callback(hwnd, _):
        if user32.IsWindowVisible(hwnd) and process_name(hwnd) in processes:
            found.append(hwnd)
        return True

    user32.EnumWindows(WNDENUMPROC(callback), 0)
    return found


def locked():
    desktop = user32.OpenInputDesktop(0, False, 0x0100)  # DESKTOP_SWITCHDESKTOP fails while the screen is locked
    if not desktop:
        return True
    user32.CloseDesktop(desktop)
    return False


def bring_to_front(hwnd):
    """Maximize a window and make it the foreground window. Return True when it is in front."""
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, SW_RESTORE)
    user32.ShowWindow(hwnd, SW_MAXIMIZE)
    for _ in range(4):
        if user32.GetForegroundWindow() == hwnd:
            return True
        press([(KEYS["alt"], False), (KEYS["alt"], True)])  # a key press lets this process move the foreground
        user32.BringWindowToTop(hwnd)
        user32.SetForegroundWindow(hwnd)
        time.sleep(0.3)
    return user32.GetForegroundWindow() == hwnd


def guard(hwnd):
    """Keys and clicks go only to hwnd: bring it back to the front, or stop."""
    if locked():
        raise Problem("screen locked", "unlock the screen, then run the job again")
    if user32.GetForegroundWindow() != hwnd and not bring_to_front(hwnd):
        raise Problem("focus lost", "another window took the front; leave the mouse and keyboard alone, "
                                    "then run the job again")


# --- keyboard, mouse, and clipboard ------------------------------------------------

def press(events):
    """Send (virtual key, key up) pairs, with scan codes, which Notepad needs."""
    inputs = (INPUT * len(events))()
    for item, (vk, up) in zip(inputs, events):
        item.type = INPUT_KEYBOARD
        flags = (KEYEVENTF_KEYUP if up else 0) | (KEYEVENTF_EXTENDEDKEY if vk in EXTENDED else 0)
        item.u.ki = KEYBDINPUT(vk, user32.MapVirtualKeyW(vk, 0), flags, 0, 0)
    user32.SendInput(len(events), inputs, ctypes.sizeof(INPUT))


def keys(hwnd, spec, times=1):
    """Press a combination such as "ctrl+f" in hwnd, times times."""
    codes = [KEYS[name] if name in KEYS else ord(name.upper()) for name in spec.lower().split("+")]
    modifiers, key = codes[:-1], codes[-1]
    left = times
    while left > 0:
        batch = min(left, 40)
        guard(hwnd)
        events = [(code, False) for code in modifiers]
        for _ in range(batch):
            events += [(key, False), (key, True)]
        events += [(code, True) for code in reversed(modifiers)]
        press(events)
        left -= batch
        time.sleep(0.15)


def mouse_button(down):
    item = INPUT()
    item.type = INPUT_MOUSE
    item.u.mi = MOUSEINPUT(0, 0, 0, MOUSEEVENTF_LEFTDOWN if down else MOUSEEVENTF_LEFTUP, 0, 0)
    user32.SendInput(1, ctypes.byref(item), ctypes.sizeof(INPUT))


def drag(hwnd, start, end):
    """Hold the left mouse button from one screen point to another in hwnd, as a person selects text."""
    guard(hwnd)
    user32.SetCursorPos(*start)
    time.sleep(0.15)
    mouse_button(True)
    try:
        time.sleep(0.15)
        for step in range(1, 13):
            user32.SetCursorPos(round(start[0] + (end[0] - start[0]) * step / 12),
                                round(start[1] + (end[1] - start[1]) * step / 12))
            time.sleep(0.03)
        time.sleep(0.15)
    finally:
        mouse_button(False)
    time.sleep(0.4)


def open_clipboard():
    for _ in range(40):
        if user32.OpenClipboard(None):
            return True
        time.sleep(0.05)
    return False


def get_clipboard():
    if not open_clipboard():
        return None
    try:
        if not user32.IsClipboardFormatAvailable(CF_UNICODETEXT):
            return None
        handle = user32.GetClipboardData(CF_UNICODETEXT)
        if not handle:
            return None
        pointer = kernel32.GlobalLock(handle)
        try:
            return ctypes.wstring_at(pointer)
        finally:
            kernel32.GlobalUnlock(handle)
    finally:
        user32.CloseClipboard()


def set_clipboard(text):
    data = text.encode("utf-16-le") + b"\0\0"
    if not open_clipboard():
        raise Problem("clipboard busy", "another program holds the clipboard; run the job again")
    try:
        user32.EmptyClipboard()
        handle = kernel32.GlobalAlloc(0x0002, len(data))  # GMEM_MOVEABLE
        pointer = kernel32.GlobalLock(handle)
        ctypes.memmove(pointer, data, len(data))
        kernel32.GlobalUnlock(handle)
        if not user32.SetClipboardData(CF_UNICODETEXT, handle):
            kernel32.GlobalFree(handle)
    finally:
        user32.CloseClipboard()


def copy_selection(hwnd):
    """Copy the selection in hwnd and return it, or "" when nothing was copied."""
    set_clipboard(SENTINEL)
    keys(hwnd, "ctrl+c")
    time.sleep(0.4)
    copied = get_clipboard()
    return "" if copied in (None, SENTINEL) else copied


# --- text -----------------------------------------------------------------------

QUOTE_MARKS = str.maketrans({"\u2018": "'", "\u2019": "'", "\u201a": "'", "\u201b": "'", "\u2032": "'",
                             "\u201c": '"', "\u201d": '"', "\u201e": '"', "\u201f": '"', "\u2033": '"',
                             "\u2013": "-", "\u2014": "-", "\u2212": "-"})
# Marks that a PDF reader may leave in place of a hyphen that breaks a word at a line end.
LINE_END_HYPHENS = {"\u00ad", "\u0002", "\ufffe"}


def squash(text):
    """Text in one form for comparing a selection with a quote."""
    text = unicodedata.normalize("NFKC", text).translate(QUOTE_MARKS)
    text = "".join(ch for ch in text if ch not in LINE_END_HYPHENS and ch != "\u200b")
    return " ".join(text.split())


def same_text(copied, quote):
    a, b = squash(copied), squash(quote)
    if a == b:
        return True
    # A hyphen that only breaks a word at a line end may be kept or dropped by a copy.
    return a.replace("- ", "").replace("-", "") == b.replace("- ", "").replace("-", "")


def quote_pattern(quote):
    """A pattern for the quote that allows any spacing and either form of quote marks."""
    classes = {"'": "['\u2018\u2019]", "\u2018": "['\u2018\u2019]", "\u2019": "['\u2018\u2019]",
               '"': "[\"\u201c\u201d]", "\u201c": "[\"\u201c\u201d]", "\u201d": "[\"\u201c\u201d]"}
    words = ["".join(classes.get(ch, re.escape(ch)) for ch in word) for word in quote.split()]
    return r"\s+".join(words)


def read_text(path):
    raw = path.read_bytes()
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16")
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return raw.decode("cp1252", errors="replace")


def closest_text(text, quote):
    """The file's words nearest to a quote it does not hold, or None."""
    words, wanted = text.split(), quote.split()
    if not words or not wanted:
        return None
    head = " ".join(wanted[:8]).casefold()
    best, best_score = None, 0.0
    for start in range(0, len(words), max(1, len(wanted) // 3)):
        window = " ".join(words[start:start + len(wanted)])
        score = difflib.SequenceMatcher(None, head, window[:len(head) + 20].casefold()).ratio()
        if score > best_score:
            best, best_score = window, score
    return best if best_score >= 0.5 else None


# --- screenshots ----------------------------------------------------------------

def monitor_box(hwnd):
    """The screen rectangle (left, top, right, bottom) of the monitor that shows hwnd."""
    monitor = user32.MonitorFromWindow(hwnd, 2)  # MONITOR_DEFAULTTONEAREST
    info = MONITORINFO()
    info.cbSize = ctypes.sizeof(MONITORINFO)
    user32.GetMonitorInfoW(monitor, ctypes.byref(info))
    box = info.rcMonitor
    return box.left, box.top, box.right, box.bottom


def capture(hwnd):
    """The full screen that shows hwnd, as an image."""
    box = monitor_box(hwnd)
    guard(hwnd)
    time.sleep(0.3)
    return grab(box)


def grab(box):
    try:
        return ImageGrab.grab(bbox=box, include_layered_windows=True, all_screens=True)
    except OSError:
        raise Problem("screen locked", "the screen could not be captured; unlock it, then run the job again")


def owner(path):
    try:
        with Image.open(path) as image:
            return getattr(image, "text", {}).get(SET_KEY)
    except Exception:
        return None


def free(folder, job, set_name, replace):
    """Stop before any work when the screenshot's name holds a screenshot of another post or assignment."""
    target = folder / "screenshots" / job["screenshot"]
    if target.exists() and not replace and owner(target) != set_name:
        raise Problem("taken", f"{target.name} already holds a screenshot of {owner(target) or 'something else'}; "
                               "ask the user, then run the job again with --replace")


def save(image, folder, job, set_name):
    target = folder / "screenshots" / job["screenshot"]
    target.parent.mkdir(parents=True, exist_ok=True)
    info = PngImagePlugin.PngInfo()
    info.add_text(SET_KEY, set_name)
    info.add_text("Evidence-Entry", str(job.get("entry", "")))
    info.add_text("Evidence-Source", str(job.get("file") or job.get("url") or ""))
    image.save(target, pnginfo=info)
    return target


def keep_for_look(image, job):
    """Save the screen of a failed job where Claude Code can look at it."""
    path = Path(tempfile.gettempdir()) / f"evidence-problem-{int(job['number']):02d}.png"
    image.save(path)
    return path


# --- the prompt and its files -----------------------------------------------------

def read_prompt(prompt):
    path = Path(prompt)
    if not path.is_file():
        raise Problem("prompt not found", f"there is no file at {path}")
    match = re.search(r"^```json[ \t]*\r?\n(.*?)^```", path.read_text(encoding="utf-8-sig"), re.S | re.M)
    if not match:
        raise Problem("no jobs", f"{path.name} has no ```json block of jobs")
    data = json.loads(match.group(1))
    return data["set"], {int(job["number"]): job for job in data["jobs"]}


def loose(name):
    return re.sub(r"[^0-9a-z]+", "", name.casefold())


def find_file(name, folder):
    """The course file with this name in folder or a folder under it: (path, note)."""
    exact, similar = [], []
    for path in folder.rglob("*"):
        if not path.is_file() or "screenshots" in path.relative_to(folder).parts[:-1]:
            continue
        if path.name.casefold() == name.casefold():
            exact.append(path)
        elif loose(path.name) == loose(name):
            similar.append(path)
    for found, note in ((exact, ""), (similar, " (found under a similar name)")):
        if found:
            found.sort(key=lambda item: (len(item.parts), str(item)))
            return found[0], note
    raise Problem("file not found", f"no file named \"{name}\" in {folder} or the folders under it")


# --- PDF files: where the quote sits -------------------------------------------------
#
# Chrome shows PDFs with PDFium, so pypdfium2, which wraps PDFium too, reads the file's
# characters, their boxes, and the page's shape as Chrome will show them.

class PdfQuote:
    """Where a quote sits in a PDF, and how Chrome shows its page."""

    def __init__(self, page, pages, size, first, last, edges, copy):
        self.page, self.pages = page, pages  # the page's number (the first page is 1), the number of pages
        self.size = size                     # the page's width and height in points, as shown
        self.first, self.last = first, last  # where a selection of the quote starts and ends (see
        #                                      char_point), as fractions of the shown page's width and height
        self.edges = edges                   # the colors of the page's left and right edges
        self.copy = copy                     # whether the PDF lets Chrome copy its text


def page_chars(textpage):
    """The page's characters, one per character index, as PDFium reads them."""
    codes = (pdfium.FPDFText_GetUnicode(textpage, index) for index in range(pdfium.FPDFText_CountChars(textpage)))
    return [chr(code) if code < 0x110000 else "\ufffd" for code in codes]


def quote_span(chars, quote):
    """The indexes of the quote's first and last characters in a page's characters, or None.

    Spaces and line breaks do not count, so the quote may wrap across lines. A hyphen that breaks a
    word at a line end may be in the quote or not."""
    wanted = "".join(squash(quote).split())
    if not wanted:
        return None
    for keep_hyphens in (True, False):
        text, owner_of = [], []
        for index, ch in enumerate(chars):
            if ch in LINE_END_HYPHENS or (ch == "-" and line_ends_after(chars, index)):
                if not keep_hyphens:
                    continue
                ch = "-"
            for part in unicodedata.normalize("NFKC", ch).translate(QUOTE_MARKS):
                if not part.isspace():
                    text.append(part)
                    owner_of.append(index)
        start = "".join(text).find(wanted)
        if start >= 0:
            return owner_of[start], owner_of[start + len(wanted) - 1]
    return None


def line_ends_after(chars, index):
    """Whether only spaces stand between the character at index and a line break."""
    for ch in chars[index + 1:index + 4]:
        if ch in "\r\n":
            return True
        if not ch.isspace():
            return False
    return False


def char_point(textpage, index, share):
    """A point in a character, in the page's points: share of the way across the width it takes on its
    line, at the middle of its glyph's height.

    Chrome ends a selection at the side of the character nearer the mouse, so 0.25 starts a selection
    just before the character and 0.75 ends one just after it, even a pixel off."""
    left, right, bottom, top = ctypes.c_double(), ctypes.c_double(), ctypes.c_double(), ctypes.c_double()
    if not pdfium.FPDFText_GetCharBox(textpage, index, ctypes.byref(left), ctypes.byref(right),
                                      ctypes.byref(bottom), ctypes.byref(top)):
        raise Problem("quote not placed", "PDFium gives no box for a character of the quote; take this "
                                          "screenshot by hand")
    start, end = left.value, right.value
    line = pdfium.FS_RECTF()
    if pdfium.FPDFText_GetLooseCharBox(textpage, index, ctypes.byref(line)) and line.right > line.left:
        start, end = line.left, line.right
    return start + share * (end - start), (bottom.value + top.value) / 2


def shown_at(page, size, point):
    """Where a point of the page shows, as fractions of the shown page's width and height."""
    width = 100000
    height = max(1, round(width * size[1] / size[0]))
    x, y = ctypes.c_int(), ctypes.c_int()
    pdfium.FPDF_PageToDevice(page, 0, 0, width, height, 0, point[0], point[1], ctypes.byref(x), ctypes.byref(y))
    return x.value / width, y.value / height


def edge_colors(page, size):
    """The colors of the page's left and right edges, drawn on white as Chrome draws a page."""
    width = 80
    height = max(10, round(width * size[1] / size[0]))
    bitmap = pdfium.FPDFBitmap_Create(width, height, 0)
    try:
        pdfium.FPDFBitmap_FillRect(bitmap, 0, 0, width, height, 0xFFFFFFFF)
        pdfium.FPDF_RenderPageBitmap(bitmap, page, 0, 0, width, height, 0, 0)
        stride = pdfium.FPDFBitmap_GetStride(bitmap)
        data = ctypes.string_at(pdfium.FPDFBitmap_GetBuffer(bitmap), stride * height)
    finally:
        pdfium.FPDFBitmap_Destroy(bitmap)
    image = Image.frombuffer("RGB", (width, height), data, "raw", "BGRX", stride, 1)

    def median(x):
        column = [image.getpixel((x, y)) for y in range(height // 10, height - height // 10)]
        return tuple(sorted(channel)[len(channel) // 2] for channel in zip(*column))

    return median(0), median(width - 1)


def find_pdf_quote(path, quote, hint):
    """Find the quote in the PDF, from the page the job gives outward: a PdfQuote. Raise Problem."""
    try:
        document = pypdfium2.PdfDocument(str(path))
    except Exception as error:
        raise Problem("PDF not readable", f"{path.name} could not be opened: {error}")
    try:
        count = len(document)
        start = min(max(int(hint or 1) - 1, 0), max(count - 1, 0))
        hint_text = ""
        for index in sorted(range(count), key=lambda number: (abs(number - start), number)):
            page = document[index]
            textpage = pdfium.FPDFText_LoadPage(page.raw)
            try:
                chars = page_chars(textpage)
                span = quote_span(chars, quote)
                if span is None:
                    if index == start:
                        hint_text = "".join(" " if ch in "\r\n" else ch for ch in chars)
                    continue
                size = (pdfium.FPDF_GetPageWidthF(page.raw), pdfium.FPDF_GetPageHeightF(page.raw))
                first = shown_at(page.raw, size, char_point(textpage, span[0], 0.25))
                last = shown_at(page.raw, size, char_point(textpage, span[1], 0.75))
                copy = bool(pdfium.FPDF_GetDocPermissions(document.raw) & COPY_ALLOWED)
                return PdfQuote(index + 1, count, size, first, last, edge_colors(page.raw, size), copy)
            finally:
                pdfium.FPDFText_ClosePage(textpage)
                page.close()
    finally:
        document.close()
    near = closest_text(hint_text, quote)
    raise Problem("quote not found", f"{path.name} does not hold the quote"
                  + (f". Closest text on page {start + 1}: \"{near}\"" if near else ""))


# --- PDF files in Chrome ---------------------------------------------------------------

def registry_value(root, key, name=""):
    try:
        with winreg.OpenKey(root, key) as handle:
            return winreg.QueryValueEx(handle, name)[0]
    except OSError:
        return None


def find_chrome():
    commands = []
    for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        for base in (r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths",
                     r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\App Paths"):
            commands.append(registry_value(root, base + r"\chrome.exe"))
    for base in (os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)"), os.environ.get("LOCALAPPDATA")):
        if base:
            commands.append(os.path.join(base, r"Google\Chrome\Application\chrome.exe"))
    for command in commands:
        if not command:
            continue
        command = os.path.expandvars(command)
        match = re.match(r'\s*"([^"]+)"|\s*(\S+\.exe)', command, re.I)
        exe = (match.group(1) or match.group(2)) if match else command
        if os.path.isfile(exe):
            return exe
    return None


def browser_windows():
    """Chrome's browser windows, front to back."""
    found = []
    for hwnd in top_windows(CHROME):
        rect = rect_of(hwnd)
        if class_name(hwnd) == "Chrome_WidgetWin_1" and window_text(hwnd) \
                and rect.right - rect.left > 300 and rect.bottom - rect.top > 200:
            found.append(hwnd)
    return found


def open_pdf(chrome, path, page):
    """Open the PDF in a new, maximized Chrome window, at a page and zoomed so the whole page shows."""
    url = path.absolute().as_uri() + f"#page={page}&view=Fit"
    before = set(browser_windows())
    subprocess.Popen([chrome, "--new-window", url])
    began = time.time()
    while time.time() - began < 30:
        opened = [hwnd for hwnd in browser_windows() if hwnd not in before]
        if opened:
            front = user32.GetForegroundWindow()
            window = front if front in opened else opened[0]
            if not bring_to_front(window):
                raise Problem("focus lost", "Chrome could not come to the front; run the job again")
            return window
        time.sleep(0.2)
    raise Problem("Chrome did not open", f"no new Chrome window opened {path.name}")


def near_color(pixel, color):
    return max(abs(pixel[0] - color[0]), abs(pixel[1] - color[1]), abs(pixel[2] - color[2])) <= EDGE_TOLERANCE


def column_run(pixels, x, y, color, height):
    """The first and last row of the run of the color through (x, y) in column x."""
    first = last = y
    while first > 0 and near_color(pixels[x, first - 1], color):
        first -= 1
    while last < height - 1 and near_color(pixels[x, last + 1], color):
        last += 1
    return first, last


def find_page(image, size, edges, span):
    """Where Chrome shows the page in a picture of the screen: (left, top, right, bottom), inclusive, or None.

    The page's left edge is the first column, within span (the window's columns), whose pixels take
    the color of the page's left edge in a run at least 40% of the screen high. That run's height and
    the page's shape give the right edge, which must hold the color of the page's right edge in the
    same rows, with another color just right of it."""
    pixels = image.load()
    width, height = image.size
    lo, hi = max(span[0], 1), min(span[1], width - 1)
    for y in (height * 5 // 10, height * 6 // 10, height * 4 // 10, height * 7 // 10):
        for x in range(lo, hi):
            if not near_color(pixels[x, y], edges[0]) or near_color(pixels[x - 1, y], edges[0]):
                continue
            top, bottom = column_run(pixels, x, y, edges[0], height)
            if bottom - top + 1 < 0.4 * height:
                continue
            guess = x + round((bottom - top + 1) * size[0] / size[1]) - 1
            for right in (guess, guess - 1, guess + 1, guess - 2, guess + 2):
                if not x < right < hi or not near_color(pixels[right, y], edges[1]) \
                        or near_color(pixels[right + 1, y], edges[1]):
                    continue
                right_top, right_bottom = column_run(pixels, right, y, edges[1], height)
                if abs(right_top - top) <= 2 and abs(right_bottom - bottom) <= 2:
                    return x, top, right, bottom
    return None


def wait_for_page(window, quote, job):
    """Wait until Chrome shows the whole page, drawn and still: its rectangle on the screen, inclusive."""
    began, seen, image = time.time(), [], None
    while time.time() - began < PAGE_WAIT:
        guard(window)
        box = monitor_box(window)
        image = grab(box)
        rect = rect_of(window)
        found = find_page(image, quote.size, quote.edges, (rect.left - box[0], rect.right - box[0]))
        if found:
            seen.append((found, image.crop((found[0], found[1], found[2] + 1, found[3] + 1))))
            # The page holds still for three pictures in a row: Chrome has drawn it.
            if len(seen) >= 3 and all(item[0] == found and not ImageChops.difference(item[1], seen[-1][1]).getbbox()
                                      for item in seen[-3:]):
                return found[0] + box[0], found[1] + box[1], found[2] + box[0], found[3] + box[1]
        else:
            seen = []
        time.sleep(0.5)
    where = keep_for_look(image, job) if image else None
    raise Problem("page not shown", f"Chrome did not show the whole of page {quote.page} within {PAGE_WAIT} seconds; "
                  "when Chrome downloads PDFs instead of showing them, turn on Open PDFs in Chrome in its settings "
                  "(Privacy and security, Site settings, PDF documents)" + (f". The screen is at {where}" if where else ""))


def screen_point(rect, fraction):
    left, top, right, bottom = rect
    return round(left + fraction[0] * (right - left + 1)), round(top + fraction[1] * (bottom - top + 1))


def take_pdf(job, path):
    if pypdfium2 is None:
        raise Problem("pypdfium2 missing", "run  python -m pip install pypdfium2")
    chrome = find_chrome()
    if not chrome:
        raise Problem("Chrome not found", "install Google Chrome, or take this screenshot by hand")
    quote = find_pdf_quote(path, job["quote"], job.get("page"))
    window = open_pdf(chrome, path, quote.page)
    try:
        return select_in_chrome(window, quote, job)
    finally:
        if len(browser_windows()) > 1:  # the last Chrome window stays, so Chrome keeps running
            user32.PostMessageW(window, WM_CLOSE, 0, 0)


def select_in_chrome(window, quote, job):
    rect = wait_for_page(window, quote, job)
    first, last = screen_point(rect, quote.first), screen_point(rect, quote.last)
    before = grab((rect[0], rect[1], rect[2] + 1, rect[3] + 1))
    image, copied = None, ""
    # From the first character to the last; when that selects nothing, as a press on a link does,
    # from the last character back to the first.
    for start, end in ((first, last), (last, first)):
        drag(window, start, end)
        user32.SetCursorPos(max(rect[0] - 20, 0), rect[1] + 40)  # off the page, so nothing shows a hover
        image = capture(window)
        if not quote.copy:
            break
        copied = copy_selection(window)
        if copied:
            break
        time.sleep(0.6)  # so the next press is not a double click
    if quote.copy and not same_text(copied, job["quote"]):
        where = keep_for_look(image, job)
        got = " ".join(copied.split())[:300] if copied else "nothing"
        raise Problem("selection differs", f"the selection copies as \"{got}\". The screen is at {where}")
    box = monitor_box(window)
    shown = image.crop((rect[0] - box[0], rect[1] - box[1], rect[2] - box[0] + 1, rect[3] - box[1] + 1))
    if not quote.copy and not ImageChops.difference(before, shown).getbbox():
        where = keep_for_look(image, job)
        raise Problem("nothing selected", f"the page did not change when the helper selected the quote. "
                                          f"The screen is at {where}")
    note = f"page {quote.page} of {quote.pages}"
    if job.get("page") and int(job["page"]) != quote.page:
        note += f", not page {job['page']} as the job gives"
    if not quote.copy:
        note += ", the PDF does not allow copying, so the selection is not checked: look at the screenshot"
    return image, note


# --- Notepad ----------------------------------------------------------------------

def unblock(path):
    """Remove the mark Windows puts on downloaded files, so Notepad opens the file without asking."""
    try:
        os.remove(str(path) + ":Zone.Identifier")
    except OSError:  # no mark, or a drive that keeps none, such as Google Drive
        pass


def notepad_window(name):
    for hwnd in top_windows(NOTEPAD):
        title = window_text(hwnd).lstrip("*").casefold()
        if title.startswith(name.casefold() + " - "):
            return hwnd
    return None


def open_text(path):
    unblock(path)
    subprocess.Popen(["notepad.exe", str(path)])
    began = time.time()
    while time.time() - began < 20:
        hwnd = notepad_window(path.name)
        if hwnd:
            time.sleep(0.8)  # the text loads
            if not bring_to_front(hwnd):
                raise Problem("focus lost", "Notepad could not come to the front; run the job again")
            return hwnd
        time.sleep(0.3)
    raise Problem("Notepad did not open", f"{path.name} did not open in Notepad")


def take_text(job, path):
    text = read_text(path)
    match = re.search(quote_pattern(job["quote"]), text)
    if not match:
        near = closest_text(text, job["quote"])
        raise Problem("quote not found", f"{path.name} does not hold the quote"
                      + (f". Closest text: \"{near}\"" if near else ""))
    span = match.group(0)
    head = re.split(r"\r\n|\n|\r", span, maxsplit=1)[0]  # Notepad's find box takes one line
    if len(head) > SEARCH_LIMIT:
        cut = head.rfind(" ", 0, SEARCH_LIMIT)
        head = head[:cut if cut > 0 else SEARCH_LIMIT].rstrip()
    rest = len(span[len(head):].replace("\r\n", "\n"))  # one Shift+Right per character; a line break is one
    starts = [found.start() for found in re.finditer(re.escape(head), text, re.I)]
    first = starts.index(match.start()) + 1 if match.start() in starts else 1
    tries = [first] + [number for number in range(1, min(len(starts), 10) + 1) if number != first]

    window = open_text(path)
    if window_text(window).startswith("*"):
        raise Problem("unsaved changes", f"Notepad shows unsaved changes in {path.name}; save or undo them, "
                                         "then run the job again")
    copied = ""
    for presses in tries:
        keys(window, "esc")
        keys(window, "ctrl+home")
        keys(window, "ctrl+f")
        time.sleep(0.5)
        keys(window, "ctrl+a")
        set_clipboard(head)
        keys(window, "ctrl+v")
        time.sleep(0.4)
        if window_text(window).startswith("*"):  # the text went into the file, not the find box
            for _ in range(3):
                keys(window, "ctrl+z")
                time.sleep(0.3)
            state = "undone" if not window_text(window).startswith("*") else "NOT undone: press Ctrl+Z in Notepad"
            raise Problem("typed into the file", f"the search text went into {path.name} ({state})")
        keys(window, "enter", presses)
        keys(window, "esc")
        time.sleep(0.4)
        if rest:
            keys(window, "shift+right", rest)
        copied = copy_selection(window)
        if same_text(copied, span):
            image = capture(window)
            return image, f"line {text.count(chr(10), 0, match.start()) + 1}"
    got = " ".join(copied.split())[:300] if copied else "nothing"
    where = keep_for_look(capture(window), job)
    raise Problem("selection differs", f"the selection copies as \"{got}\". The screen is at {where}")


# --- commands ---------------------------------------------------------------------

def check(prompt, folder):
    problems = []
    print(f"resources folder: {folder}")
    print(f"screenshots go to: {folder / 'screenshots'}")
    if Image is None:
        problems.append("Pillow is not installed: run  python -m pip install pillow")
    if locked():
        problems.append("the screen is locked: unlock it")
    chrome = find_chrome()
    notepad = shutil.which("notepad.exe")
    print(f"Chrome: {chrome or 'not found'}")
    print(f"Notepad: {notepad or 'not found'}")
    set_name, jobs = read_prompt(prompt)
    print(f"prompt: {set_name}, {len(jobs)} jobs")
    pdf_jobs = False
    for number, job in sorted(jobs.items()):
        target = folder / "screenshots" / job["screenshot"]
        if target.exists() and Image is not None and owner(target) != set_name:
            problems.append(f"job {number}: {target.name} already holds a screenshot of "
                            f"{owner(target) or 'something else'}; ask the user before replacing it")
        if "file" not in job:
            continue
        try:
            path, note = find_file(job["file"], folder)
        except Problem as problem:
            problems.append(f"job {number}: {problem.detail}")
            continue
        suffix = path.suffix.lower()
        if suffix == ".pdf":
            pdf_jobs = True
        if suffix == ".pdf" and not chrome:
            problems.append(f"job {number}: {path.name} needs Chrome, which is not installed")
        elif suffix in TEXT_FILES and not notepad:
            problems.append(f"job {number}: {path.name} needs Notepad, which is not found")
        elif suffix != ".pdf" and suffix not in TEXT_FILES:
            problems.append(f"job {number}: {path.name} is not a PDF, .md, or .txt file")
        elif note:
            print(f"job {number}: {job['file']} is {path.relative_to(folder)}{note}")
    if pdf_jobs and pypdfium2 is None:
        problems.append("pypdfium2, which finds the quotes in PDF files, is not installed: "
                        "run  python -m pip install pypdfium2")
    for problem in problems:
        print(f"problem: {problem}")
    if not problems:
        print("ready")
    return 2 if problems else 0


def run_job(command, prompt, number, title, replace, folder):
    if Image is None:
        raise Problem("Pillow missing", "run  python -m pip install pillow")
    if locked():
        raise Problem("screen locked", "unlock the screen, then run the job again")
    set_name, jobs = read_prompt(prompt)
    if number not in jobs:
        raise Problem("no such job", f"the prompt has no job {number}")
    job = jobs[number]
    free(folder, job, set_name, replace)
    saved_clipboard = get_clipboard()
    try:
        if command == "shot":
            if "url" not in job:
                raise Problem("file job", f"job {number} is a file: use take")
            if not title:
                raise Problem("no title", "give --title with words from the browser tab's title")
            match = [hwnd for hwnd in top_windows(BROWSERS)
                     if title.casefold() in window_text(hwnd).casefold() and class_name(hwnd).startswith("Chrome_")]
            if not match:
                raise Problem("browser window not found", f"no Chrome window has \"{title}\" in its title")
            if not bring_to_front(match[0]):
                raise Problem("focus lost", "Chrome could not come to the front; run the job again")
            time.sleep(0.8)
            image, note = capture(match[0]), job["url"]
        else:
            if "file" not in job:
                raise Problem("web job", f"job {number} is a web page: mark the words in Chrome, then use shot")
            path, found_as = find_file(job["file"], folder)
            suffix = path.suffix.lower()
            if suffix == ".pdf":
                image, note = take_pdf(job, path)
            elif suffix in TEXT_FILES:
                image, note = take_text(job, path)
            else:
                raise Problem("not a PDF, .md, or .txt file", f"{path.name} gets no screenshot")
            checked = "" if "not checked" in note else ", selection checked"
            note = f"{path.name}{found_as}, {note}{checked}"
        target = save(image, folder, job, set_name)
        print(f"saved {target.relative_to(folder)}: {note}")
        return 0
    finally:
        if saved_clipboard is not None:
            try:
                set_clipboard(saved_clipboard)
            except Problem:
                pass


def main(argv=None):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description="Take evidence screenshots on Windows.")
    parser.add_argument("command", choices=("check", "take", "shot"))
    parser.add_argument("prompt", help="the screenshot prompt file")
    parser.add_argument("number", nargs="?", type=int, help="the job's number")
    parser.add_argument("--title", help="shot: words from the browser tab's title")
    parser.add_argument("--replace", action="store_true", help="replace a screenshot of another post or assignment")
    args = parser.parse_args(argv)
    folder = Path.cwd()
    try:
        if args.command == "check":
            return check(args.prompt, folder)
        if args.number is None:
            parser.error(f"{args.command} needs the job's number")
        return run_job(args.command, args.prompt, args.number, args.title, args.replace, folder)
    except Problem as problem:
        print(f"problem: {problem.kind}: {problem.detail}")
        return 2 if problem.kind in ("prompt not found", "no jobs", "Pillow missing", "pypdfium2 missing") else 1
    except (ValueError, KeyError) as error:
        print(f"problem: the prompt's jobs block cannot be read: {error}")
        return 2


if __name__ == "__main__":
    sys.exit(main())
