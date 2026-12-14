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

check   Checks this computer and the jobs: an unlocked screen, Pillow, Foxit Reader,
        Notepad, each job's file in this folder, and screenshots that another post or
        assignment already holds. Prints "ready" when every job can run.
take    A file job. Opens the file (a PDF in Foxit Reader; a .md or .txt file in Notepad,
        unblocked first), maximizes the window, zooms a PDF to Fit Page so the whole page
        shows, searches for the quote, selects it, checks the selection by copying it, and
        saves the full screen.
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

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

# Per-monitor DPI awareness, so window rectangles and screen pixels use the same units.
try:
    user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
except (AttributeError, OSError):
    user32.SetProcessDPIAware()

FOXIT = {"foxitreader.exe", "foxitpdfreader.exe", "foxitphantompdf.exe", "foxitpdfeditor.exe"}
NOTEPAD = {"notepad.exe"}
BROWSERS = {"chrome.exe", "msedge.exe"}
TEXT_FILES = {".md", ".txt"}
SET_KEY = "Evidence-Set"        # PNG text field: the post or assignment a screenshot belongs to
SEARCH_LIMIT = 120              # characters put in Notepad's find box, which keeps 127
SEARCH_WAIT = 60                # seconds Foxit Reader may take to search a long PDF
SENTINEL = "\u2063evidence-helper\u2063"
PAGE_TEXT = re.compile(r"\((\d+)\s*/\s*(\d+)\)|(\d+)\s*/\s*(\d+)")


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


class GUITHREADINFO(ctypes.Structure):
    _fields_ = [("cbSize", wt.DWORD), ("flags", wt.DWORD), ("hwndActive", wt.HWND), ("hwndFocus", wt.HWND),
                ("hwndCapture", wt.HWND), ("hwndMenuOwner", wt.HWND), ("hwndMoveSize", wt.HWND),
                ("hwndCaret", wt.HWND), ("rcCaret", wt.RECT)]


def prototype(function, restype, *argtypes):
    function.restype = restype
    function.argtypes = list(argtypes)


prototype(user32.EnumWindows, wt.BOOL, WNDENUMPROC, wt.LPARAM)
prototype(user32.EnumChildWindows, wt.BOOL, wt.HWND, WNDENUMPROC, wt.LPARAM)
prototype(user32.GetParent, wt.HWND, wt.HWND)
prototype(user32.GetWindowTextLengthW, ctypes.c_int, wt.HWND)
prototype(user32.GetWindowTextW, ctypes.c_int, wt.HWND, wt.LPWSTR, ctypes.c_int)
prototype(user32.GetClassNameW, ctypes.c_int, wt.HWND, wt.LPWSTR, ctypes.c_int)
prototype(user32.IsWindowVisible, wt.BOOL, wt.HWND)
prototype(user32.IsIconic, wt.BOOL, wt.HWND)
prototype(user32.GetWindowThreadProcessId, wt.DWORD, wt.HWND, ctypes.POINTER(wt.DWORD))
prototype(user32.GetGUIThreadInfo, wt.BOOL, wt.DWORD, ctypes.POINTER(GUITHREADINFO))
prototype(user32.GetForegroundWindow, wt.HWND)
prototype(user32.SetForegroundWindow, wt.BOOL, wt.HWND)
prototype(user32.AttachThreadInput, wt.BOOL, wt.DWORD, wt.DWORD, wt.BOOL)
prototype(user32.SetFocus, wt.HWND, wt.HWND)
prototype(user32.BringWindowToTop, wt.BOOL, wt.HWND)
prototype(user32.ShowWindow, wt.BOOL, wt.HWND, ctypes.c_int)
prototype(user32.GetWindowRect, wt.BOOL, wt.HWND, ctypes.POINTER(wt.RECT))
prototype(user32.SendMessageTimeoutW, ctypes.c_ssize_t, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM,
          wt.UINT, wt.UINT, ctypes.POINTER(ctypes.c_size_t))
prototype(user32.PostMessageW, wt.BOOL, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)
prototype(user32.SendInput, wt.UINT, wt.UINT, ctypes.POINTER(INPUT), ctypes.c_int)
prototype(user32.MapVirtualKeyW, wt.UINT, wt.UINT, wt.UINT)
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
prototype(kernel32.GetCurrentThreadId, wt.DWORD)
prototype(kernel32.GlobalAlloc, ctypes.c_void_p, wt.UINT, ctypes.c_size_t)
prototype(kernel32.GlobalLock, ctypes.c_void_p, ctypes.c_void_p)
prototype(kernel32.GlobalUnlock, wt.BOOL, ctypes.c_void_p)
prototype(kernel32.GlobalFree, ctypes.c_void_p, ctypes.c_void_p)

WM_GETTEXT, WM_GETTEXTLENGTH, BM_CLICK, WM_COMMAND = 0x000D, 0x000E, 0x00F5, 0x0111
ID_EDIT_COPY = 0xE122  # Copy, the command that Foxit Reader's Ctrl+C runs
SMTO_ABORTIFHUNG = 0x0002
CF_UNICODETEXT = 13
INPUT_KEYBOARD = 1
KEYEVENTF_EXTENDEDKEY, KEYEVENTF_KEYUP = 0x0001, 0x0002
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


def child_windows(hwnd):
    found = []

    def callback(child, _):
        found.append(child)
        return True

    user32.EnumChildWindows(hwnd, WNDENUMPROC(callback), 0)
    return found


def control_text(hwnd):
    """A control's text, read without waiting on a busy window."""
    result = ctypes.c_size_t()
    if not user32.SendMessageTimeoutW(hwnd, WM_GETTEXTLENGTH, 0, 0, SMTO_ABORTIFHUNG, 500, ctypes.byref(result)):
        return ""
    buffer = ctypes.create_unicode_buffer(result.value + 1)
    address = ctypes.cast(buffer, ctypes.c_void_p).value
    if not user32.SendMessageTimeoutW(hwnd, WM_GETTEXT, result.value + 1, address, SMTO_ABORTIFHUNG, 500,
                                      ctypes.byref(result)):
        return ""
    return buffer.value


def focused_control(hwnd):
    """The control with the keyboard focus in hwnd's thread, or None."""
    info = GUITHREADINFO()
    info.cbSize = ctypes.sizeof(GUITHREADINFO)
    if user32.GetGUIThreadInfo(user32.GetWindowThreadProcessId(hwnd, None), ctypes.byref(info)):
        return info.hwndFocus
    return None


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
    """Keys go only to hwnd: bring it back to the front, or stop."""
    if locked():
        raise Problem("screen locked", "unlock the screen, then run the job again")
    if user32.GetForegroundWindow() != hwnd and not bring_to_front(hwnd):
        raise Problem("focus lost", "another window took the front; leave the mouse and keyboard alone, "
                                    "then run the job again")


# --- keyboard and clipboard -----------------------------------------------------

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


def squash(text):
    """Text in one form for comparing a selection with a quote."""
    text = unicodedata.normalize("NFKC", text).replace("\u00ad", "").translate(QUOTE_MARKS)
    return " ".join(text.split())


def same_text(copied, quote):
    a, b = squash(copied), squash(quote)
    if a == b:
        return True
    # A hyphen that only breaks a word at a line end may be kept or dropped by a copy.
    return a.replace("- ", "").replace("-", "") == b.replace("- ", "").replace("-", "")


def quote_variants(quote):
    """The quote as given, then with curly quote marks, then with straight ones."""
    curly = re.sub(r"(^|[\s(\[])\"", "\\1\u201c", quote).replace('"', "\u201d").replace("'", "\u2019")
    straight = quote.translate(str.maketrans({"\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"'}))
    found = []
    for text in (quote, curly, straight):
        if text not in found:
            found.append(text)
    return found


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

def capture(hwnd):
    """The full screen that shows hwnd, as an image."""
    monitor = user32.MonitorFromWindow(hwnd, 2)  # MONITOR_DEFAULTTONEAREST
    info = MONITORINFO()
    info.cbSize = ctypes.sizeof(MONITORINFO)
    user32.GetMonitorInfoW(monitor, ctypes.byref(info))
    box = info.rcMonitor
    guard(hwnd)
    time.sleep(0.3)
    return grab((box.left, box.top, box.right, box.bottom))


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


# --- Foxit Reader -----------------------------------------------------------------

def registry_value(root, key, name=""):
    try:
        with winreg.OpenKey(root, key) as handle:
            return winreg.QueryValueEx(handle, name)[0]
    except OSError:
        return None


def find_foxit():
    commands = []
    for prog_id in ("FoxitPDFReader.Document", "FoxitReader.Document", "FoxitPDFEditor.Document",
                    "FoxitPhantomPDF.Document"):
        commands.append(registry_value(winreg.HKEY_CLASSES_ROOT, prog_id + r"\shell\open\command"))
    for exe in ("FoxitPDFReader.exe", "FoxitReader.exe"):
        for root in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
            for base in (r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths",
                         r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\App Paths"):
                commands.append(registry_value(root, base + "\\" + exe))
    for base in (os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)")):
        if base:
            commands.append(os.path.join(base, r"Foxit Software\Foxit PDF Reader\FoxitPDFReader.exe"))
            commands.append(os.path.join(base, r"Foxit Software\Foxit Reader\FoxitReader.exe"))
    for command in commands:
        if not command:
            continue
        match = re.match(r'\s*"([^"]+)"|\s*(\S+\.exe)', command, re.I)
        exe = (match.group(1) or match.group(2)) if match else command
        if os.path.isfile(exe):
            return exe
    return None


def foxit_window():
    for hwnd in top_windows(FOXIT):
        if class_name(hwnd) != "#32770" and "foxit" in window_text(hwnd).lower():
            return hwnd
    return None


def foxit_dialog():
    """Foxit Reader's message box, such as "No matches were found": (hwnd, its text), or None."""
    for hwnd in top_windows(FOXIT):
        if class_name(hwnd) == "#32770":
            text = " ".join(control_text(child) for child in child_windows(hwnd) if class_name(child) == "Static")
            return hwnd, " ".join(text.split())
    return None


def dismiss(dialog):
    """Press the OK button of a Foxit Reader message box."""
    for child in child_windows(dialog):
        if class_name(child) == "Button" and window_text(child).replace("&", "").strip().lower() == "ok":
            user32.PostMessageW(child, BM_CLICK, 0, 0)
            time.sleep(0.6)
            return
    raise Problem("Foxit Reader message", "a message box with no OK button is open; close it, "
                                          "then run the job again")


def foxit_boxes(main):
    """Foxit Reader's find box (the rightmost text box in the ribbon) and page box (in the status bar)."""
    find, page = None, None
    for child in child_windows(main):
        if class_name(child) != "Edit" or not user32.IsWindowVisible(child):
            continue
        parent = class_name(user32.GetParent(child))
        if parent.startswith("BCGPRibbonStatusBar"):
            page = page or child
        elif parent.startswith("BCGPRibbonBar") and (find is None or rect_of(child).left > rect_of(find).left):
            find = child
    return find, page


def page_number(page_box):
    """(page index, page count) from Foxit Reader's page box, such as "12 / 340" or "xii (12 / 340)"."""
    match = PAGE_TEXT.search(control_text(page_box)) if page_box else None
    if not match:
        return None
    numbers = [int(value) for value in match.groups() if value]
    return numbers[0], numbers[1]


def page_window(main):
    """The window that shows the PDF's pages (the largest visible FoxitDocWnd), or None."""
    best, best_size = None, 0
    for child in child_windows(main):
        if class_name(child) == "FoxitDocWnd" and user32.IsWindowVisible(child):
            rect = rect_of(child)
            size = (rect.right - rect.left) * (rect.bottom - rect.top)
            if size > best_size:
                best, best_size = child, size
    return best


def document_area(main):
    """The screen rectangle that shows the PDF's pages."""
    page = page_window(main)
    rect = rect_of(page or main)
    if page:
        return rect.left, rect.top, rect.right, rect.bottom
    height = rect.bottom - rect.top
    return rect.left, rect.top + height // 6, rect.right, rect.bottom - height // 16


def open_pdf(path):
    exe = find_foxit()
    if not exe:
        raise Problem("Foxit Reader not found", "install Foxit Reader, or take this screenshot by hand")
    dialog = foxit_dialog()
    if dialog:
        raise Problem("Foxit Reader message", f"Foxit Reader shows \"{dialog[1]}\"; close it, then run the job again")
    before = foxit_window()
    title = window_text(before) if before else None
    subprocess.Popen([exe, str(path)])
    began = time.time()
    while time.time() - began < 40:
        main = foxit_window()
        # The title changes to the document's; it stays when the document was already the open tab.
        if main and (window_text(main) != title or time.time() - began > 5) and page_number(foxit_boxes(main)[1]):
            time.sleep(1.0)  # the pages draw
            if not bring_to_front(main):
                raise Problem("focus lost", "Foxit Reader could not come to the front; run the job again")
            return main
        time.sleep(0.3)
    raise Problem("Foxit Reader did not open", f"{path.name} did not open in Foxit Reader")


def fit_page(main):
    """Zoom Foxit Reader to Fit Page (Ctrl+0), so one whole page fits on the screen."""
    keys(main, "ctrl+0")
    time.sleep(1.0)  # the pages draw at the new zoom


def foxit_find(main, find, text):
    """Put text in Foxit Reader's find box. Only text reaches the box: the keys stop unless it has the focus."""
    for _ in range(3):
        keys(main, "ctrl+f")
        time.sleep(0.4)
        if focused_control(main) == find:
            break
        keys(main, "esc")
        time.sleep(0.3)
    else:
        raise Problem("find box", "Ctrl+F did not reach Foxit Reader's find box, so nothing was typed")
    keys(main, "ctrl+a")
    set_clipboard(text)
    if focused_control(main) != find:
        raise Problem("find box", "the focus left Foxit Reader's find box, so nothing was typed")
    keys(main, "ctrl+v")
    time.sleep(0.3)
    if squash(control_text(find)) != squash(text):
        raise Problem("find box", "the quote did not reach Foxit Reader's find box, so nothing was searched")


def foxit_next(main, find):
    """Press Enter in the find box and wait for the search: "found", "none", or "no more"."""
    if focused_control(main) != find:
        raise Problem("find box", "the focus left Foxit Reader's find box; run the job again")
    area = document_area(main)
    last = grab(area)
    keys(main, "enter")
    began, changed = time.time(), None
    while time.time() - began < SEARCH_WAIT:
        time.sleep(0.25)
        dialog = foxit_dialog()
        if dialog:
            dismiss(dialog[0])
            return "no more" if "more" in dialog[1].lower() else "none"
        now = grab(area)
        if ImageChops.difference(now, last).getbbox():
            last, changed = now, time.time()
        elif changed and time.time() - changed >= 0.8:
            return "found"  # the view moved or the highlight appeared, then held still
    return "found"


def focus_page(main):
    """Put the keyboard focus on the pages, where Foxit Reader's page keys work. A click would change the
    selection, and Esc clears it in a Foxit Reader that has just started."""
    page = page_window(main)
    thread, mine = user32.GetWindowThreadProcessId(main, None), kernel32.GetCurrentThreadId()
    if page and user32.AttachThreadInput(mine, thread, True):
        try:
            user32.SetFocus(page)  # works only while this thread shares Foxit Reader's input
        finally:
            user32.AttachThreadInput(mine, thread, False)
        time.sleep(0.2)
    if not page or focused_control(main) != page:
        raise Problem("focus lost", "the keyboard focus did not reach Foxit Reader's pages; run the job again")


def show_whole_page(main, pages):
    """Show the page with the quote from its top, so the screen holds the whole page.

    The search moves a quote that sits low on a page to the middle of the screen, which shows the bottom
    of its page and the top of the next one. One page on and back again (back and on, from the last
    page) shows the page from its top."""
    shown = page_number(pages)
    if not shown or shown[1] < 2:
        return
    focus_page(main)
    there, back = ("ctrl+pagedown", "ctrl+pageup") if shown[0] < shown[1] else ("ctrl+pageup", "ctrl+pagedown")
    keys(main, there)
    if page_once(pages, lambda now: now not in (None, shown)) == shown:
        return  # the page keys did nothing: keep the view the search left
    keys(main, back)
    now = page_once(pages, lambda now: now == shown)
    if now != shown:
        raise Problem("page moved", f"Foxit Reader shows page {now[0] if now else '?'}, not page {shown[0]} with "
                                    "the quote; run the job again")
    time.sleep(0.5)  # the page draws


def page_once(pages, wanted, wait=3.0):
    """What the page box shows once wanted(it) holds, or after wait seconds."""
    began = time.time()
    while True:
        now = page_number(pages)
        if wanted(now) or time.time() - began > wait:
            return now
        time.sleep(0.1)


def foxit_copy(main):
    """Copy Foxit Reader's selection and return it, or "" when nothing was copied.

    Foxit Reader's Copy command copies the selection on the page wherever the keyboard focus is, even in
    the find box, where the search leaves it. Esc to leave the find box would clear the selection in a
    Foxit Reader that has just started."""
    set_clipboard(SENTINEL)
    result = ctypes.c_size_t()
    user32.SendMessageTimeoutW(main, WM_COMMAND, ID_EDIT_COPY, 0, SMTO_ABORTIFHUNG, 3000, ctypes.byref(result))
    time.sleep(0.4)
    copied = get_clipboard()
    return "" if copied in (None, SENTINEL) else copied


def take_pdf(job, path):
    main = open_pdf(path)
    fit_page(main)
    find, pages = foxit_boxes(main)
    if not find:
        raise Problem("find box not found", "this Foxit Reader has no find box where the helper looks; "
                                            "take this screenshot by hand")
    result = "none"
    for text in quote_variants(job["quote"]):
        foxit_find(main, find, text)
        result = foxit_next(main, find)
        if result == "no more":  # a search from the quote already selected: search once more
            result = foxit_next(main, find)
        if result == "found":
            break
    if result != "found":
        raise Problem("quote not found", f"Foxit Reader finds no match for the quote in {path.name}")
    wanted = job.get("page")
    shown = page_number(pages)
    seen = set()
    while wanted and shown and shown[0] != wanted and shown[0] not in seen and len(seen) < 15:
        seen.add(shown[0])  # the words also sit on another page: go to the next match
        if foxit_next(main, find) != "found":
            foxit_next(main, find)  # past the last match: back to the first one
            shown = page_number(pages)
            break
        shown = page_number(pages)
    show_whole_page(main, pages)
    image = capture(main)
    copied = foxit_copy(main)
    if not same_text(copied, job["quote"]):
        where = keep_for_look(image, job)
        got = " ".join(copied.split())[:300] if copied else "nothing"
        raise Problem("selection differs", f"the selection copies as \"{got}\". The screen is at {where}")
    note = f"page {shown[0]} of {shown[1]}" if shown else "page unknown"
    if wanted and shown and shown[0] != wanted:
        note += f", not page {wanted} as the job gives"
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
    foxit = find_foxit()
    notepad = shutil.which("notepad.exe")
    print(f"Foxit Reader: {foxit or 'not found'}")
    print(f"Notepad: {notepad or 'not found'}")
    set_name, jobs = read_prompt(prompt)
    print(f"prompt: {set_name}, {len(jobs)} jobs")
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
        if suffix == ".pdf" and not foxit:
            problems.append(f"job {number}: {path.name} needs Foxit Reader, which is not installed")
        elif suffix in TEXT_FILES and not notepad:
            problems.append(f"job {number}: {path.name} needs Notepad, which is not found")
        elif suffix != ".pdf" and suffix not in TEXT_FILES:
            problems.append(f"job {number}: {path.name} is not a PDF, .md, or .txt file")
        elif note:
            print(f"job {number}: {job['file']} is {path.relative_to(folder)}{note}")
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
            note = f"{path.name}{found_as}, {note}, selection checked"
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
        return 2 if problem.kind in ("prompt not found", "no jobs", "Pillow missing") else 1
    except (ValueError, KeyError) as error:
        print(f"problem: the prompt's jobs block cannot be read: {error}")
        return 2


if __name__ == "__main__":
    sys.exit(main())
