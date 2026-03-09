#!/usr/bin/env python3
"""
Where Was I?
------------
A Windows system tray app that captures context snapshots — quick notes
tied to whatever app you're working in — so you never lose your place.

Press Shift+Alt+Space to capture. When you return to an app you've
logged before, your last note pops up automatically.

Built with:
- customtkinter  — modern UI
- pystray        — system tray
- keyboard       — global hotkey
- pywin32        — active window detection
- Pillow         — icon generation
"""

# ─────────────────────────────────────────────────────────
# WINDOWS APP IDENTITY
# ─────────────────────────────────────────────────────────

try:
    import ctypes
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
        "WhereWasI.App.1.0"
    )
except Exception:
    pass

# ─────────────────────────────────────────────────────────
# DETACH FROM TERMINAL
# ─────────────────────────────────────────────────────────

import sys, os, io

# Only detach from terminal when launched directly (not from an IDE/debugger)
# VSCode and other IDEs set TERM_PROGRAM or use pythonw already, skip in those cases
_in_ide = (
    os.environ.get("TERM_PROGRAM") is not None or      # VSCode terminal
    os.environ.get("VSCODE_PID") is not None or        # VSCode debugger
    os.environ.get("PYCHARM_HOSTED") is not None or    # PyCharm
    hasattr(sys, "gettrace") and sys.gettrace() is not None  # any debugger
)
if not _in_ide and sys.executable and sys.executable.endswith("python.exe"):
    import subprocess
    pythonw = sys.executable.replace("python.exe", "pythonw.exe")
    if os.path.exists(pythonw):
        subprocess.Popen([pythonw] + sys.argv)
        sys.exit()

# ─────────────────────────────────────────────────────────
# AUTO-INSTALL DEPENDENCIES
# ─────────────────────────────────────────────────────────

import subprocess as _sp

REQUIRED = ["customtkinter", "pystray", "Pillow", "keyboard", "pywin32", "psutil"]

def _install_if_missing(packages):
    for pkg in packages:
        import_name = {
            "Pillow":  "PIL",
            "pywin32": "win32gui",
        }.get(pkg, pkg)
        try:
            __import__(import_name)
        except ImportError:
            print(f"Installing {pkg}...")
            _sp.check_call(
                [sys.executable, "-m", "pip", "install", pkg],
                stdout=_sp.DEVNULL, stderr=_sp.DEVNULL
            )

_install_if_missing(REQUIRED)

# ─────────────────────────────────────────────────────────
# IMPORTS
# ─────────────────────────────────────────────────────────

import json, threading, time, math, io, tempfile, re
from datetime import datetime
from PIL import Image, ImageDraw
import customtkinter as ctk
import pystray
import keyboard
import win32gui, win32process
import psutil

# ─────────────────────────────────────────────────────────
# PATHS & CONFIG
# ─────────────────────────────────────────────────────────

# ── Data directory resolution ─────────────────────────────
# On first run, we write a small bootstrap file next to the
# script that records where the user chose to store their data.
# Every subsequent run reads that file to find the data dir.
# This means the script itself can live anywhere.

SCRIPT_DIR      = os.path.dirname(os.path.abspath(__file__))
DEFAULT_DATA_DIR = os.path.join(
    os.environ.get("APPDATA", SCRIPT_DIR), "WhereWasI"
)
_DATA_DIR_REG_KEY   = "Software\\WhereWasI"
_DATA_DIR_REG_VALUE = "DataDir"

def get_data_dir():
    """
    Returns the user's chosen data directory from the registry.
    Falls back to None if not set (first run).
    No files written next to the script.
    """
    try:
        import winreg
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                             _DATA_DIR_REG_KEY, 0, winreg.KEY_READ)
        d, _ = winreg.QueryValueEx(key, _DATA_DIR_REG_VALUE)
        winreg.CloseKey(key)
        if d and os.path.exists(d):
            return d
    except Exception:
        pass
    return None

def set_data_dir(path):
    """Save the chosen data directory to the registry and create it."""
    os.makedirs(path, exist_ok=True)
    try:
        import winreg
        key = winreg.CreateKey(winreg.HKEY_CURRENT_USER, _DATA_DIR_REG_KEY)
        winreg.SetValueEx(key, _DATA_DIR_REG_VALUE, 0, winreg.REG_SZ, path)
        winreg.CloseKey(key)
    except Exception:
        pass

def data_path(filename):
    """Returns full path to a data file in the user's data directory."""
    d = get_data_dir() or DEFAULT_DATA_DIR
    return os.path.join(d, filename)

# File paths — resolved dynamically so they follow the data dir
def SNAPSHOTS_FILE(): return data_path("snapshots.json")
def SETTINGS_FILE():  return data_path("settings.json")
def ACK_FILE():       return data_path("acknowledged.json")

DEFAULT_SETTINGS = {
    "hotkey":          "shift+ctrl+space",
    "theme":           "dark",
    "sort_by":         "newest",
    "run_on_boot":     True,
    "ui_scale":        1.0,
    "filter_visible":  True,   # Whether filter bar is shown
}


# ── Windows startup registry helpers ────────────────────

STARTUP_REG_KEY  = r"Software\Microsoft\Windows\CurrentVersion\Run"
STARTUP_APP_NAME = "WhereWasI"


def is_in_startup():
    """Returns True if the app is registered to run on Windows boot."""
    try:
        import winreg
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, STARTUP_REG_KEY, 0,
                             winreg.KEY_READ)
        winreg.QueryValueEx(key, STARTUP_APP_NAME)
        winreg.CloseKey(key)
        return True
    except Exception:
        return False


def add_to_startup():
    """Registers the app in the Windows startup registry."""
    try:
        import winreg
        if getattr(sys, 'frozen', False):
            # Running as PyInstaller EXE — register the EXE directly
            value = f'"{sys.executable}"'
        else:
            # Running as a script — register pythonw + script path
            exe      = sys.executable
            pythonw  = os.path.join(os.path.dirname(exe), "pythonw.exe")
            launcher = pythonw if os.path.exists(pythonw) else exe
            script   = os.path.abspath(__file__)
            value    = f'"{launcher}" "{script}"'
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, STARTUP_REG_KEY, 0,
                             winreg.KEY_SET_VALUE)
        winreg.SetValueEx(key, STARTUP_APP_NAME, 0, winreg.REG_SZ, value)
        winreg.CloseKey(key)
        return True
    except Exception:
        return False


def remove_from_startup():
    """Removes the app from the Windows startup registry."""
    try:
        import winreg
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, STARTUP_REG_KEY, 0,
                             winreg.KEY_SET_VALUE)
        winreg.DeleteValue(key, STARTUP_APP_NAME)
        winreg.CloseKey(key)
        return True
    except Exception:
        return False

# ─────────────────────────────────────────────────────────
# THEMES
# Two complete themes — user toggles in settings
# ─────────────────────────────────────────────────────────

THEMES = {
    "dark": {
        "bg":        "#080c10",   # Deep ink — almost black, not flat
        "card":      "#0f1419",   # Slightly lifted surface
        "card2":     "#141b22",   # Secondary surface
        "border":    "#1e2730",   # Subtle border, not harsh
        "accent":    "#4f9eff",   # Cooler, more refined blue
        "accent2":   "#f4a261",   # Warm amber for contrast
        "good":      "#3dd68c",   # Softer green
        "bad":       "#f47067",
        "text":      "#dce8f5",   # Slightly cool white — easier on eyes
        "subtext":   "#526270",   # Muted blue-grey
        "input_bg":  "#0b0f14",
        "hover":     "#161d25",
        "tag_bg":    "#162032",
        "tag_text":  "#6db3ff",
        "divider":   "#141b22",
        "note_bg":   "#0d1520",   # Subtle blue tint for note text areas
    },
    "light": {
        "bg":        "#f0f4f8",   # Warm off-white — not clinical
        "card":      "#ffffff",
        "card2":     "#e8edf2",
        "border":    "#c8d4de",
        "accent":    "#1a6fd4",
        "accent2":   "#e07b39",
        "good":      "#1e8a4a",
        "bad":       "#c93030",
        "text":      "#1a2332",
        "subtext":   "#5a6a7a",
        "input_bg":  "#ffffff",
        "hover":     "#e4eaf0",
        "tag_bg":    "#dceeff",
        "tag_text":  "#1a5caa",
        "divider":   "#dde4eb",
        "note_bg":   "#f5f8fc",
    }
}

# ─────────────────────────────────────────────────────────
# SETTINGS
# ─────────────────────────────────────────────────────────

def load_settings():
    if os.path.exists(SETTINGS_FILE()):
        try:
            with open(SETTINGS_FILE()) as f:
                s = json.load(f)
            # Merge with defaults so new keys always exist
            return {**DEFAULT_SETTINGS, **s}
        except Exception:
            pass
    return DEFAULT_SETTINGS.copy()

def save_settings(settings):
    with open(SETTINGS_FILE(), "w") as f:
        json.dump(settings, f, indent=2)

# ─────────────────────────────────────────────────────────
# SNAPSHOTS
# Each snapshot: { id, app_name, window_title, note, tag, timestamp }
# ─────────────────────────────────────────────────────────

def load_snapshots():
    if os.path.exists(SNAPSHOTS_FILE()):
        try:
            with open(SNAPSHOTS_FILE()) as f:
                return json.load(f)
        except Exception:
            pass
    return []

def save_snapshots(snapshots):
    with open(SNAPSHOTS_FILE(), "w") as f:
        json.dump(snapshots, f, indent=2)

def add_snapshot(app_name, window_title, note, tag=""):
    snapshots = load_snapshots()
    snapshot  = {
        "id":           int(time.time() * 1000),
        "app_name":     app_name,
        "window_title": window_title,
        "note":         note.strip(),
        "tag":          tag.strip(),
        "timestamp":    datetime.now().isoformat(),
    }
    snapshots.insert(0, snapshot)   # newest first in file
    save_snapshots(snapshots)
    return snapshot

def delete_snapshot(snapshot_id):
    snapshots = [s for s in load_snapshots() if s["id"] != snapshot_id]
    save_snapshots(snapshots)

def get_last_snapshot_for_app(app_name):
    """Returns the most recent snapshot for a given app, or None."""
    for s in load_snapshots():
        if s["app_name"].lower() == app_name.lower():
            return s
    return None


# ── Acknowledgement tracking ──────────────────────────────
# Persisted to disk so acknowledgements survive app restarts.
# A new snapshot for the same app clears the acknowledgement.

_last_recall_time = {}       # app_name -> timestamp of last recall
RECALL_COOLDOWN_S = 600      # 10 minutes between recalls for same app


def _load_ack():
    """Load acknowledged snapshot IDs from disk."""
    if os.path.exists(ACK_FILE()):
        try:
            with open(ACK_FILE()) as f:
                return set(json.load(f))
        except Exception:
            pass
    return set()


def _save_ack(ack_set):
    """Persist acknowledged snapshot IDs to disk."""
    with open(ACK_FILE(), "w") as f:
        json.dump(list(ack_set), f)


def acknowledge_snapshot(snapshot_id):
    """Mark a snapshot as acknowledged — persists across restarts."""
    ack = _load_ack()
    ack.add(snapshot_id)
    _save_ack(ack)


def clear_acknowledgement_for_app(app_name):
    """
    Called when a new snapshot is saved for an app.
    Removes all previous acknowledgements for that app so the
    new snapshot will be recalled next time the user returns.
    """
    ack       = _load_ack()
    snapshots = load_snapshots()
    for s in snapshots:
        if s["app_name"].lower() == app_name.lower():
            ack.discard(s["id"])
    _save_ack(ack)


def should_recall(snapshot):
    """
    Returns True if the recall popup should be shown.
    False if: already acknowledged on disk, or cooldown hasn't passed.
    """
    if snapshot["id"] in _load_ack():
        return False
    last = _last_recall_time.get(snapshot["app_name"], 0)
    if time.time() - last < RECALL_COOLDOWN_S:
        return False
    return True


def record_recall(app_name):
    """Record the time of a recall so cooldown can be enforced."""
    _last_recall_time[app_name] = time.time()

def get_all_app_names():
    """Returns sorted unique list of app names from all snapshots."""
    names = sorted(set(s["app_name"] for s in load_snapshots()))
    return names

def get_all_tags():
    """Returns sorted unique list of tags."""
    tags = sorted(set(s["tag"] for s in load_snapshots() if s["tag"]))
    return tags

# ─────────────────────────────────────────────────────────
# ACTIVE WINDOW DETECTION
# Uses win32gui to get the foreground window's process name
# and title — no recording, just reading metadata.
# ─────────────────────────────────────────────────────────

def get_active_window():
    """
    Returns (app_name, window_title) of the currently focused window.
    app_name is the process executable name without extension.
    Returns (None, None) if it can't be determined.
    """
    try:
        hwnd  = win32gui.GetForegroundWindow()
        title = win32gui.GetWindowText(hwnd)
        _, pid = win32process.GetWindowThreadProcessId(hwnd)
        proc  = psutil.Process(pid)
        # Strip .exe and clean up
        app_name = os.path.splitext(proc.name())[0]
        return app_name, title
    except Exception:
        return None, None

# ─────────────────────────────────────────────────────────
# APP COLOR EXTRACTION
# Gets the dominant visible color from an app's exe icon.
# Cached to disk so it only runs once per app ever.
# Falls back to a palette of colors if extraction fails.
# ─────────────────────────────────────────────────────────

def _color_cache_file():
    return data_path("app_colors.json")

def _load_color_cache():
    try:
        with open(_color_cache_file()) as f:
            return json.load(f)
    except Exception:
        return {}

def _save_color_cache(cache):
    try:
        with open(_color_cache_file(), "w") as f:
            json.dump(cache, f)
    except Exception:
        pass

_FALLBACK_COLORS = [
    "#4f9eff", "#f4a261", "#3dd68c", "#c084fc",
    "#fb7185", "#38bdf8", "#facc15", "#4ade80",
    "#e879f9", "#2dd4bf", "#f97316", "#a78bfa",
]

def get_app_color(app_name):
    """
    Returns a hex color string for the given app.
    Tries to extract the dominant color from the app's exe icon.
    Results are cached so extraction only happens once per app.
    Falls back to a stable palette color if extraction fails.
    """
    cache = _load_color_cache()
    key   = app_name.lower()

    if key in cache:
        return cache[key]

    color = _extract_exe_color(app_name)
    if not color:
        # Stable fallback — same app always gets same color
        color = _FALLBACK_COLORS[
            sum(ord(c) for c in key) % len(_FALLBACK_COLORS)
        ]

    cache[key] = color
    _save_color_cache(cache)
    return color


def _extract_exe_color(app_name):
    """
    Finds the running exe for app_name, extracts its icon,
    and returns the dominant non-background color as a hex string.
    Returns None if anything fails.
    """
    try:
        import win32gui, win32con, win32ui
        from PIL import Image
        import psutil as _ps

        # Find exe path from running processes
        exe_path = None
        target   = (app_name.lower() + ".exe")
        for proc in _ps.process_iter(["name", "exe"]):
            try:
                if proc.info["name"] and proc.info["name"].lower() == target:
                    exe_path = proc.info["exe"]
                    break
            except Exception:
                continue

        if not exe_path or not os.path.exists(exe_path):
            return None

        # Extract icon from exe
        large, small = win32gui.ExtractIconEx(exe_path, 0)
        if not large:
            return None

        hicon = large[0]
        ico_x = win32api_get_icon_size()
        hdc   = win32ui.CreateDCFromHandle(win32gui.GetDC(0))
        hbmp  = win32ui.CreateBitmap()
        hbmp.CreateCompatibleBitmap(hdc, ico_x, ico_x)
        hdc2  = hdc.CreateCompatibleDC()
        hdc2.SelectObject(hbmp)
        hdc2.DrawIcon((0, 0), hicon)
        win32gui.DestroyIcon(hicon)

        bmpinfo  = hbmp.GetInfo()
        bmpstr   = hbmp.GetBitmapBits(True)
        img      = Image.frombuffer(
            "RGBA",
            (bmpinfo["bmWidth"], bmpinfo["bmHeight"]),
            bmpstr, "raw", "BGRA", 0, 1
        )

        # Clean up GDI objects
        hdc2.DeleteDC()
        hdc.DeleteDC()

        return _dominant_color(img)

    except Exception:
        return None


def win32api_get_icon_size():
    try:
        import win32api, win32con
        return win32api.GetSystemMetrics(win32con.SM_CXICON)
    except Exception:
        return 32


def _dominant_color(img):
    """
    Finds the most visually prominent color in an icon image.
    Ignores near-white, near-black, and transparent pixels —
    we want the app's brand color, not background fill.
    Returns a hex string like '#4f9eff', or None if nothing usable found.
    """
    img   = img.convert("RGBA").resize((24, 24), Image.LANCZOS)
    pixels = list(img.getdata())

    color_counts = {}
    for r, g, b, a in pixels:
        if a < 128:
            continue   # skip transparent
        # Skip near-white and near-black
        brightness = (r * 299 + g * 587 + b * 114) // 1000
        if brightness > 220 or brightness < 30:
            continue
        # Quantize to reduce noise
        r2, g2, b2 = (r // 32) * 32, (g // 32) * 32, (b // 32) * 32
        key = (r2, g2, b2)
        color_counts[key] = color_counts.get(key, 0) + 1

    if not color_counts:
        return None

    r, g, b = max(color_counts, key=color_counts.get)
    # Boost saturation slightly so it reads well as a UI accent
    r = min(255, int(r * 1.1))
    g = min(255, int(g * 1.1))
    b = min(255, int(b * 1.1))
    return f"#{r:02x}{g:02x}{b:02x}"


# ─────────────────────────────────────────────────────────
# APP ICON
# A bold speech bubble with a question mark —
# reads clearly at 16x16 tray size.
# ─────────────────────────────────────────────────────────

# ── Logo image loading ───────────────────────────────────
# Logo PNGs live in an `assets` folder next to the script.
# logo_512.png  — used for APP_ICON (tray + UI)
# logo_1024.png — used for ICO generation (taskbar sharpness)

def _load_logo(filename, fallback_size=256):
    """
    Loads a logo PNG from the assets folder next to the script.
    Tries multiple base paths to handle different launch contexts.
    Falls back to a plain yellow square if nothing is found.
    """
    candidates = set()

    # 1. Next to the script file itself
    candidates.add(os.path.dirname(os.path.abspath(__file__)))
    # 2. Next to the entry point (sys.argv[0])
    candidates.add(os.path.dirname(os.path.abspath(sys.argv[0])))
    # 3. Current working directory
    candidates.add(os.path.abspath(os.getcwd()))
    # 4. Walk up from __file__ up to 3 levels (catches nested project structures)
    p = os.path.dirname(os.path.abspath(__file__))
    for _ in range(3):
        candidates.add(p)
        p = os.path.dirname(p)

    for base in candidates:
        path = os.path.join(base, "assets", filename)
        if os.path.exists(path):
            return Image.open(path).convert("RGBA")

    # Fallback — plain yellow square so the app still launches
    return Image.new("RGBA", (fallback_size, fallback_size), (255, 229, 102, 255))


def make_app_icon(size=256):
    """Returns the app logo at the requested size."""
    img = _load_logo("logo_512.png", fallback_size=size)
    if size != img.width or size != img.height:
        img = img.resize((size, size), Image.LANCZOS)
    return img


# Generate at 256 for tray and in-app use
APP_ICON = make_app_icon(256)


def _generate_ico_file():
    try:
        ico_buf  = io.BytesIO()
        # Use the full 1024px source so every ICO size is downscaled
        # from a higher-res original — this is what makes the taskbar sharp.
        # APP_ICON is only 256px which would make the 256 ICO entry blurry.
        src1024  = _load_logo("logo_1024.png", fallback_size=1024)
        img_256  = src1024.resize((256, 256), Image.LANCZOS)
        img_48   = src1024.resize((48,  48),  Image.LANCZOS)
        img_32   = src1024.resize((32,  32),  Image.LANCZOS)
        img_16   = src1024.resize((16,  16),  Image.LANCZOS)
        img_256.save(
            ico_buf, format="ICO",
            sizes=[(256,256),(48,48),(32,32),(16,16)],
            append_images=[img_48, img_32, img_16]
        )
        ico_buf.seek(0)
        tmp = tempfile.NamedTemporaryFile(suffix=".ico", delete=False)
        tmp.write(ico_buf.read())
        tmp.flush()
        tmp.close()
        return tmp.name
    except Exception:
        return None

_ICO_PATH = _generate_ico_file()


def set_window_icon(window):
    """
    Sets the icon on a window three ways:
    1. iconbitmap()   — title bar (tkinter native)
    2. WM_SETICON BIG — taskbar large icon (48px), what Windows actually displays
    3. WM_SETICON SMALL — alt-tab / small contexts (16px)
    iconbitmap() alone only sets ICON_SMALL which is why the taskbar shows
    a tiny blurry icon. We must send WM_SETICON with ICON_BIG explicitly.
    """
    if not _ICO_PATH:
        return

    # ── tkinter title bar icon ──
    try:
        window.iconbitmap(_ICO_PATH)
    except Exception:
        pass

    # ── Windows taskbar icon via WM_SETICON ──
    def _apply_wm_seticon():
        try:
            WM_SETICON   = 0x0080
            ICON_SMALL   = 0
            ICON_BIG     = 1
            IMAGE_ICON   = 1
            LR_LOADFROMFILE = 0x0010

            # Get the real Win32 HWND — tkinter's winfo_id() returns the
            # child window; GetParent gives us the top-level frame that
            # owns the taskbar button
            hwnd = ctypes.windll.user32.GetParent(window.winfo_id())
            if not hwnd:
                hwnd = window.winfo_id()

            ico_w = ctypes.create_unicode_buffer(_ICO_PATH)

            # 48px for taskbar (BIG), 16px for title bar chrome (SMALL)
            hicon_big = ctypes.windll.user32.LoadImageW(
                None, ico_w, IMAGE_ICON, 48, 48, LR_LOADFROMFILE
            )
            hicon_small = ctypes.windll.user32.LoadImageW(
                None, ico_w, IMAGE_ICON, 16, 16, LR_LOADFROMFILE
            )

            ctypes.windll.user32.SendMessageW(
                hwnd, WM_SETICON, ICON_BIG, hicon_big
            )
            ctypes.windll.user32.SendMessageW(
                hwnd, WM_SETICON, ICON_SMALL, hicon_small
            )
        except Exception:
            pass

    # Delay slightly so the window handle is fully realised
    window.after(50, _apply_wm_seticon)


# ─────────────────────────────────────────────────────────
# CAPTURE WINDOW
# ─────────────────────────────────────────────────────────

class CaptureWindow(ctk.CTkToplevel):
    def __init__(self, parent, app_name, window_title, theme, on_saved):
        super().__init__(parent)
        self.app_name     = app_name
        self.window_title = window_title
        self.C            = THEMES[theme]
        self.on_saved     = on_saved

        self.geometry("420x320")
        self.resizable(False, True)
        self.minsize(420, 280)
        self.overrideredirect(True)
        self.configure(fg_color=self.C["bg"])
        self.attributes("-topmost", True)
        self.protocol("WM_DELETE_WINDOW", self.cancel)

        self._build()
        self.after(200, lambda: set_window_icon(self))
        self._center()
        self.after(100, lambda: self.note_entry.focus_set())

    def _center(self):
        self.update_idletasks()
        x = (self.winfo_screenwidth()  - 420) // 2
        y = (self.winfo_screenheight() - 320) // 2
        self.geometry(f"420x320+{x}+{y}")

    def _build(self):
        C = self.C

        accent_bar = ctk.CTkFrame(self, height=3, fg_color=C["accent"], corner_radius=0)
        accent_bar.pack(fill="x")
        accent_bar.pack_propagate(False)

        ctx = ctk.CTkFrame(self, fg_color=C["card2"], corner_radius=0)
        ctx.pack(fill="x")

        ctk.CTkLabel(
            ctx, text="  capturing context in",
            font=ctk.CTkFont(size=12), text_color=C["subtext"]
        ).pack(side="left", padx=(12, 4), pady=8)

        app_display = self.app_name or "Unknown App"
        ctk.CTkLabel(
            ctx, text=app_display,
            font=ctk.CTkFont(size=13, weight="bold"),
            fg_color=C["tag_bg"], text_color=C["tag_text"], corner_radius=8
        ).pack(side="left", pady=8, padx=(0, 8), ipadx=8, ipady=2)

        if self.window_title:
            short = (self.window_title[:48] + "…") if len(self.window_title) > 48 else self.window_title
            ctk.CTkLabel(
                self, text=short,
                font=ctk.CTkFont(size=12),
                text_color=C["subtext"]
            ).pack(anchor="w", padx=16, pady=(10, 0))

        self.note_entry = ctk.CTkTextbox(
            self, height=120,
            font=ctk.CTkFont(size=15),
            fg_color=C["note_bg"], border_color=C["accent"],
            border_width=1, text_color=C["text"], wrap="word", corner_radius=8
        )
        self.note_entry.pack(fill="both", expand=True, padx=16, pady=(8, 0))
        self.note_entry.bind("<Shift-Return>", lambda e: self._save())
        self.note_entry.bind("<Escape>",       lambda e: self.cancel())

        tag_row = ctk.CTkFrame(self, fg_color="transparent")
        tag_row.pack(fill="x", padx=16, pady=(8, 0))

        self.tag_entry = ctk.CTkEntry(
            tag_row, width=130, height=28, placeholder_text="#tag",
            font=ctk.CTkFont(size=13), fg_color=C["input_bg"],
            border_color=C["border"], text_color=C["text"], corner_radius=6
        )
        self.tag_entry.pack(side="left")
        self.tag_entry.bind("<Return>", lambda e: self._save())
        self.tag_entry.bind("<Escape>", lambda e: self.cancel())

        ctk.CTkLabel(
            tag_row, text="Shift+Enter  ·  Esc to cancel",
            font=ctk.CTkFont(size=12), text_color=C["subtext"]
        ).pack(side="right")

        ctk.CTkFrame(self, height=1, fg_color=C["border"], corner_radius=0).pack(fill="x", padx=0, pady=(12, 0))

        btn_row = ctk.CTkFrame(self, fg_color=C["card2"], corner_radius=0)
        btn_row.pack(fill="x")

        ctk.CTkButton(
            btn_row, text="Save Snapshot", width=130, height=34,
            font=ctk.CTkFont(size=13, weight="bold"),
            fg_color=C["accent"], hover_color="#3b82f6",
            text_color="#ffffff", corner_radius=0, command=self._save
        ).pack(side="right")

        ctk.CTkButton(
            btn_row, text="Cancel", width=80, height=34,
            font=ctk.CTkFont(size=13),
            fg_color="transparent", hover_color=C["hover"],
            text_color=C["subtext"], corner_radius=0, command=self.cancel
        ).pack(side="right")

    def _save(self):
        note = self.note_entry.get("1.0", "end").strip()
        if not note:
            self.note_entry.configure(border_color="#f87171")
            self.after(800, lambda: self.note_entry.configure(border_color=self.C["accent"]))
            return
        tag = self.tag_entry.get().strip()
        snapshot = add_snapshot(self.app_name, self.window_title, note, tag)
        self.on_saved(snapshot)
        self.destroy()

    def cancel(self):
        self.destroy()


# ─────────────────────────────────────────────────────────
# RECALL POPUP
# ─────────────────────────────────────────────────────────

class RecallPopup(ctk.CTkToplevel):
    def __init__(self, parent, snapshot, theme):
        super().__init__(parent)
        self.snapshot = snapshot
        C = THEMES[theme]

        self.geometry("380x200")
        self.resizable(False, False)
        self.overrideredirect(True)
        self.configure(fg_color=C["bg"])
        self.attributes("-topmost", True)
        self.protocol("WM_DELETE_WINDOW", self._close_only)

        self.update_idletasks()
        sw = self.winfo_screenwidth()
        sh = self.winfo_screenheight()
        self.geometry(f"380x200+{sw-400}+{sh-250}")

        self._build(snapshot, C)
        self.after(200, lambda: set_window_icon(self))
        record_recall(snapshot["app_name"])
        self.after(100, self._get_attention)

    def _get_attention(self):
        try:
            import winsound
            winsound.MessageBeep(winsound.MB_ICONASTERISK)
        except Exception:
            pass
        try:
            import win32gui, win32con
            win32gui.FlashWindowEx(self.winfo_id(), win32con.FLASHW_ALL, 2, 500)
        except Exception:
            pass

    def _build(self, s, C):
        stripe_color = get_app_color(s["app_name"])

        ctk.CTkFrame(self, height=3, fg_color=stripe_color, corner_radius=0).pack(fill="x")

        header = ctk.CTkFrame(self, fg_color=C["card"], corner_radius=0)
        header.pack(fill="x")



        ctk.CTkLabel(
            header, text=s["app_name"],
            font=ctk.CTkFont(size=13, weight="bold"),
            fg_color=C["tag_bg"], text_color=stripe_color, corner_radius=6
        ).pack(side="right", padx=14, pady=8, ipadx=8, ipady=2)

        note_short = (s["note"][:160] + "…") if len(s["note"]) > 160 else s["note"]
        ctk.CTkLabel(
            self, text=note_short,
            font=ctk.CTkFont(size=15), text_color=C["text"],
            wraplength=340, justify="left"
        ).pack(anchor="w", padx=16, pady=(12, 4))

        ts = datetime.fromisoformat(s["timestamp"])
        ctk.CTkLabel(
            self, text=ts.strftime("%b %d  ·  %I:%M %p"),
            font=ctk.CTkFont(size=12), text_color=C["subtext"]
        ).pack(anchor="w", padx=16)

        ctk.CTkFrame(self, height=1, fg_color=C["border"], corner_radius=0).pack(fill="x", pady=(10, 0))

        btn_row = ctk.CTkFrame(self, fg_color=C["card2"], corner_radius=0)
        btn_row.pack(fill="x")

        ctk.CTkButton(
            btn_row, text="✓  Got It", width=100, height=32,
            font=ctk.CTkFont(size=13, weight="bold"),
            fg_color=stripe_color, hover_color=C["accent"],
            text_color="#ffffff", corner_radius=0, command=self._acknowledge
        ).pack(side="right")

        ctk.CTkButton(
            btn_row, text="Remind Later", width=110, height=32,
            font=ctk.CTkFont(size=13),
            fg_color="transparent", hover_color=C["hover"],
            text_color=C["subtext"], corner_radius=0, command=self._close_only
        ).pack(side="right")

    def _acknowledge(self):
        acknowledge_snapshot(self.snapshot["id"])
        try:
            self.destroy()
        except Exception:
            pass

    def _close_only(self):
        try:
            self.destroy()
        except Exception:
            pass


# ─────────────────────────────────────────────────────────
# SNAPSHOT CARD
# ─────────────────────────────────────────────────────────

class SnapshotCard(ctk.CTkFrame):
    def __init__(self, parent, snapshot, C, on_delete, **kwargs):
        super().__init__(
            parent, fg_color=C["card"],
            border_color=C["border"], border_width=1,
            corner_radius=10, **kwargs
        )
        self.snapshot  = snapshot
        self.C         = C
        self.on_delete = on_delete
        self._build()

    def _build(self):
        s = self.snapshot
        C = self.C
        stripe_color = get_app_color(s["app_name"])

        stripe = ctk.CTkFrame(self, width=3, fg_color=stripe_color, corner_radius=0)
        stripe.pack(side="left", fill="y")
        stripe.pack_propagate(False)

        inner = ctk.CTkFrame(self, fg_color="transparent")
        inner.pack(fill="both", expand=True, padx=12, pady=10)

        top = ctk.CTkFrame(inner, fg_color="transparent")
        top.pack(fill="x")

        ctk.CTkLabel(
            top, text=s["app_name"],
            font=ctk.CTkFont(size=15, weight="bold"),
            text_color=stripe_color
        ).pack(side="left")

        if s.get("tag"):
            ctk.CTkLabel(
                top, text=s["tag"],
                font=ctk.CTkFont(size=12),
                fg_color=C["tag_bg"], text_color=C["tag_text"], corner_radius=6
            ).pack(side="left", padx=(8, 0), ipadx=6, ipady=1)

        ctk.CTkButton(
            top, text="✕", width=22, height=20,
            font=ctk.CTkFont(size=12),
            fg_color="transparent", hover_color=C["hover"],
            text_color=C["subtext"], corner_radius=4,
            command=lambda: self.on_delete(s["id"])
        ).pack(side="right")

        ts = datetime.fromisoformat(s["timestamp"])
        ctk.CTkLabel(
            top, text=ts.strftime("%b %d  ·  %I:%M %p"),
            font=ctk.CTkFont(size=12), text_color=C["subtext"]
        ).pack(side="right", padx=(0, 4))

        _wt = s.get("window_title", "")
        _skip = {"where was i", "where was i?", "where_was_i"}
        if _wt and _wt != s["app_name"] and _wt.lower().strip() not in _skip:
            short = (_wt[:72] + "…") if len(_wt) > 72 else _wt
            ctk.CTkLabel(
                inner, text=short,
                font=ctk.CTkFont(size=12),
                text_color=C["subtext"],
                anchor="w", justify="left", wraplength=440
            ).pack(anchor="w", pady=(2, 4))

        ctk.CTkFrame(inner, height=1, fg_color=C["divider"], corner_radius=0).pack(fill="x", pady=(6, 6))

        ctk.CTkLabel(
            inner, text=s["note"],
            font=ctk.CTkFont(size=15), text_color=C["text"],
            wraplength=520, justify="left"
        ).pack(anchor="w")


# ─────────────────────────────────────────────────────────
# DASHBOARD WINDOW
# ─────────────────────────────────────────────────────────

class DashboardWindow(ctk.CTkToplevel):
    def __init__(self, parent, settings_ref):
        super().__init__(parent)
        self.settings = settings_ref
        self.C        = THEMES[self.settings["theme"]]

        self.geometry("660x720")
        self.minsize(500, 500)
        self.overrideredirect(True)
        self.configure(fg_color=self.C["bg"])
        self.protocol("WM_DELETE_WINDOW", self.hide)
        # Set Win32 window title so snapshots show "Where Was I?" not "CTkToplevel"
        self.title("Where Was I?")
        self.after(100, lambda: ctypes.windll.user32.SetWindowTextW(
            ctypes.windll.user32.GetParent(self.winfo_id()) or self.winfo_id(),
            "Where Was I?"
        ))

        self._build()
        self.after(200, lambda: set_window_icon(self))
        self._position()
        self._check_position()
        self.refresh()

    def _position(self):
        """
        Position the dashboard in the bottom-left of the screen with a
        small margin. If the window somehow ends up off-screen (e.g. after
        a display change), snap it back to the correct position.
        """
        self.update_idletasks()
        sw = self.winfo_screenwidth()
        sh = self.winfo_screenheight()
        w, h   = 660, 720
        margin = 16

        # Get usable screen height (above taskbar) via tkinter work area
        try:
            import ctypes
            work_area = ctypes.wintypes.RECT()
            ctypes.windll.user32.SystemParametersInfoW(48, 0, ctypes.byref(work_area), 0)
            usable_w = work_area.right  - work_area.left
            usable_h = work_area.bottom - work_area.top
            x = usable_w - w
            y = usable_h - h
        except Exception:
            x = sw - w
            y = sh - h - 48  # fallback: assume ~48px taskbar

        # Clamp — ensure fully on screen
        x = max(0, min(x, sw - w))
        y = max(0, min(y, sh - h))

        self.geometry(f"{w}x{h}+{x}+{y}")

    def _check_position(self):
        """Periodically verify the window hasn't drifted off-screen."""
        try:
            sw = self.winfo_screenwidth()
            sh = self.winfo_screenheight()
            wx = self.winfo_x()
            wy = self.winfo_y()
            ww = self.winfo_width()
            wh = self.winfo_height()
            if wx < 0 or wy < 0 or wx + ww > sw + 10 or wy + wh > sh + 10:
                self._position()
        except Exception:
            pass
        self.after(5000, self._check_position)

    def _build(self):
        C = self.C

        # ── Header ──
        header = ctk.CTkFrame(self, fg_color=C["card"], corner_radius=0)
        header.pack(fill="x")

        title_group = ctk.CTkFrame(header, fg_color="transparent")
        title_group.pack(side="left", padx=20, pady=12)
        ctk.CTkLabel(
            title_group, text="Where Was I?",
            font=ctk.CTkFont(family="Georgia", size=20, weight="bold"),
            text_color=C["text"]
        ).pack(side="left")

        right = ctk.CTkFrame(header, fg_color="transparent")
        right.pack(side="right", padx=8, pady=8)

        # Gear — fixed-size container, two buttons stacked; toggle via lift() only
        self._gear_container = ctk.CTkFrame(right, fg_color="transparent", width=34, height=30)
        self._gear_container.pack(side="right", padx=(6, 0))
        self._gear_container.pack_propagate(False)

        self.gear_btn = ctk.CTkButton(
            self._gear_container, text="⚙", width=34, height=30,
            font=ctk.CTkFont(size=16),
            fg_color="transparent", hover_color=C["hover"],
            border_color=C["border"], border_width=1,
            text_color=C["subtext"], corner_radius=6,
            command=self._toggle_settings_panel
        )
        self.gear_btn.place(x=0, y=0, relwidth=1, relheight=1)

        self._gear_x_overlay = ctk.CTkButton(
            self._gear_container, text="✕", width=34, height=30,
            font=ctk.CTkFont(size=16),
            fg_color="#7a1a1a", hover_color="#7a1a1a",
            border_color="#7a1a1a", border_width=1,
            text_color=C["text"], corner_radius=6,
            command=self._toggle_settings_panel
        )
        self._gear_x_overlay.place(x=0, y=0, relwidth=1, relheight=1)
        # Start with gear on top
        self.gear_btn.lift()

        # Hide button
        self.hide_btn = ctk.CTkButton(
            right, text="▼  Hide", width=80, height=30,
            font=ctk.CTkFont(size=13, weight="bold"),
            fg_color=C["hover"], hover_color=C["divider"],
            text_color=C["subtext"], corner_radius=8,
            command=self.hide
        )
        self.hide_btn.pack(side="right", padx=(6, 0))

        # Filter toggle
        filter_icon = "▼  Filter" if self.settings.get("filter_visible", True) else "▶  Filter"
        self.filter_toggle_btn = ctk.CTkButton(
            right, text=filter_icon, width=90, height=30,
            font=ctk.CTkFont(size=12),
            fg_color="transparent", hover_color=C["hover"],
            border_color=C["border"], border_width=1,
            text_color=C["subtext"], corner_radius=6,
            command=self._toggle_filter_bar
        )
        self.filter_toggle_btn.pack(side="right", padx=(6, 0))

        # Snapshot count label — leftmost
        self.count_label = ctk.CTkLabel(
            right, text="", font=ctk.CTkFont(size=13), text_color=C["subtext"]
        )
        self.count_label.pack(side="left", padx=(0, 8))


        # Settings panel built as a separate Toplevel — reliable with overrideredirect
        self._build_settings_panel(C)

        ctk.CTkFrame(self, height=1, fg_color=C["border"], corner_radius=0).pack(fill="x")

        # ── Filter bar ──
        self.filter_bar = ctk.CTkFrame(self, fg_color=C["card2"], corner_radius=0)
        if self.settings.get("filter_visible", True):
            self.filter_bar.pack(fill="x")

        sort_row = ctk.CTkFrame(self.filter_bar, fg_color="transparent")
        sort_row.pack(fill="x", padx=12, pady=6)

        ctk.CTkLabel(sort_row, text="Sort", font=ctk.CTkFont(size=12), text_color=C["subtext"]).pack(side="left", padx=(0, 6))
        self.sort_var = ctk.StringVar(value=self.settings["sort_by"])
        ctk.CTkOptionMenu(
            sort_row, values=["newest", "by_app", "by_date"],
            variable=self.sort_var, width=110, height=26,
            font=ctk.CTkFont(size=12),
            fg_color=C["card"], button_color=C["border"],
            button_hover_color=C["hover"], text_color=C["text"],
            dropdown_fg_color=C["card"], dropdown_text_color=C["text"],
            command=self._on_sort_change
        ).pack(side="left")

        ctk.CTkLabel(sort_row, text="App", font=ctk.CTkFont(size=12), text_color=C["subtext"]).pack(side="left", padx=(16, 6))
        self.app_filter_var = ctk.StringVar(value="All")
        self.app_menu = ctk.CTkOptionMenu(
            sort_row, values=["All"], variable=self.app_filter_var,
            width=120, height=26, font=ctk.CTkFont(size=12),
            fg_color=C["card"], button_color=C["border"],
            button_hover_color=C["hover"], text_color=C["text"],
            dropdown_fg_color=C["card"], dropdown_text_color=C["text"],
            command=self._on_filter_change
        )
        self.app_menu.pack(side="left")

        ctk.CTkLabel(sort_row, text="Tag", font=ctk.CTkFont(size=12), text_color=C["subtext"]).pack(side="left", padx=(12, 6))
        self.tag_filter_var = ctk.StringVar(value="All")
        self.tag_menu = ctk.CTkOptionMenu(
            sort_row, values=["All"], variable=self.tag_filter_var,
            width=100, height=26, font=ctk.CTkFont(size=12),
            fg_color=C["card"], button_color=C["border"],
            button_hover_color=C["hover"], text_color=C["text"],
            dropdown_fg_color=C["card"], dropdown_text_color=C["text"],
            command=self._on_filter_change
        )
        self.tag_menu.pack(side="left")

        ctk.CTkButton(
            sort_row, text="Clear", width=54, height=26,
            font=ctk.CTkFont(size=12),
            fg_color="transparent", hover_color=C["hover"],
            border_color=C["border"], border_width=1,
            text_color=C["subtext"], corner_radius=6,
            command=self._clear_filters
        ).pack(side="right")

        # ── Snapshot list ──
        self.scroll = ctk.CTkScrollableFrame(
            self, fg_color=C["bg"],
            scrollbar_button_color=C["border"],
            scrollbar_button_hover_color=C["accent"]
        )
        self.scroll.pack(fill="both", expand=True)

        # ── Footer ──
        footer = ctk.CTkFrame(self, fg_color=C["card2"], corner_radius=0)
        footer.pack(fill="x", side="bottom")
        ctk.CTkLabel(
            footer,
            text=f"{self.settings['hotkey'].upper()}  ·  capture     ✕  delete",
            font=ctk.CTkFont(size=12), text_color=C["subtext"]
        ).pack(side="left", padx=16, pady=6)
        ctk.CTkButton(
            footer, text="Quit", width=60, height=26,
            font=ctk.CTkFont(size=12),
            fg_color="transparent", hover_color=C["hover"],
            border_color=C["border"], border_width=1,
            text_color=C["subtext"], corner_radius=6,
            command=lambda: os._exit(0)
        ).pack(side="right", padx=12, pady=6)

    def _build_settings_panel(self, C):
        """
        Builds a settings frame inside the dashboard that replaces the
        snapshot list when open. Hidden by default.
        """
        self.settings_panel = ctk.CTkScrollableFrame(
            self, fg_color=C["bg"],
            scrollbar_button_color=C["border"],
            scrollbar_button_hover_color=C["accent"]
        )
        # Not packed yet — shown by _toggle_settings_panel

        def section(title):
            f = ctk.CTkFrame(self.settings_panel, fg_color="transparent")
            f.pack(fill="x", padx=16, pady=(14, 2))
            ctk.CTkLabel(f, text=title.upper(), font=ctk.CTkFont(size=11, weight="bold"),
                text_color=C["subtext"]).pack(anchor="w")
            ctk.CTkFrame(f, height=1, fg_color=C["border"], corner_radius=0).pack(fill="x", pady=(3, 0))

        def srow(label, desc=None):
            f = ctk.CTkFrame(self.settings_panel, fg_color="transparent")
            f.pack(fill="x", padx=16, pady=3)
            left = ctk.CTkFrame(f, fg_color="transparent")
            left.pack(side="left", fill="x", expand=True)
            ctk.CTkLabel(left, text=label, font=ctk.CTkFont(size=13),
                text_color=C["text"]).pack(anchor="w")
            if desc:
                ctk.CTkLabel(left, text=desc, font=ctk.CTkFont(size=11),
                    text_color=C["subtext"]).pack(anchor="w")
            return f

        # ── Appearance ──
        section("Appearance")
        r = srow("Theme")
        ts = ctk.CTkSegmentedButton(
            r, values=["Dark", "Light"], font=ctk.CTkFont(size=12),
            fg_color=C["card2"], selected_color=C["accent"],
            selected_hover_color="#3b82f6", unselected_color=C["card2"],
            unselected_hover_color=C["hover"], text_color=C["text"],
            command=self._apply_theme
        )
        ts.set("Dark" if self.settings["theme"] == "dark" else "Light")
        ts.pack(side="right")

        r2 = srow("UI Scale", "Restarts to apply")
        current_scale = float(self.settings.get("ui_scale", 1.0))
        self._scale_label = ctk.CTkLabel(r2, text=f"{int(current_scale*100)}%",
            font=ctk.CTkFont(size=12, weight="bold"), text_color=C["accent"], width=40, anchor="e")
        self._scale_label.pack(side="right", padx=(4, 0))
        self._scale_slider = ctk.CTkSlider(r2, from_=0.8, to=1.4, number_of_steps=6, width=140,
            button_color=C["accent"], button_hover_color="#3b82f6",
            progress_color=C["accent"], fg_color=C["border"], command=self._on_scale_change)
        self._scale_slider.set(current_scale)
        self._scale_slider.pack(side="right")

        # ── Behaviour ──
        section("Behaviour")
        r3 = srow("Run on Windows startup")
        self._boot_var = ctk.BooleanVar(value=is_in_startup())
        ctk.CTkSwitch(r3, text="", variable=self._boot_var,
            fg_color=C["border"], progress_color=C["accent"],
            button_color=C["text"], command=self._toggle_boot).pack(side="right", padx=4)

        # ── Hotkey ──
        section("Hotkey")
        r4 = srow("Capture hotkey", "Click Record, press your combo, then Save.")
        ctk.CTkButton(r4, text="Reset", width=58, height=26,
            font=ctk.CTkFont(size=12), fg_color="transparent",
            hover_color=C["hover"], border_color=C["border"], border_width=1,
            text_color=C["subtext"], corner_radius=6,
            command=self._reset_hotkey).pack(side="right", padx=(4, 0))
        self._hotkey_save_btn = ctk.CTkButton(r4, text="Save", width=54, height=26,
            font=ctk.CTkFont(size=12), fg_color=C["accent"],
            hover_color="#3b82f6", text_color="#ffffff", corner_radius=6,
            command=self._save_hotkey)
        self._hotkey_btn = ctk.CTkButton(r4,
            text=self.settings["hotkey"].upper(),
            width=200, height=26, font=ctk.CTkFont(size=12, weight="bold"),
            fg_color=C["tag_bg"], hover_color=C["hover"],
            border_color=C["border"], border_width=1,
            text_color=C["accent"], corner_radius=6,
            command=self._start_hotkey_record)
        self._hotkey_btn.pack(side="right", padx=4)
        self._recording_hotkey = False
        self._recorded_keys    = set()
        self._new_hotkey       = None

        # ── Data ──
        section("Data")
        r5 = srow("Data folder", get_data_dir() or DEFAULT_DATA_DIR)
        ctk.CTkButton(r5, text="Open", width=70, height=26,
            font=ctk.CTkFont(size=12), fg_color=C["tag_bg"],
            hover_color=C["hover"], text_color=C["tag_text"], corner_radius=6,
            command=self._open_data_folder).pack(side="right", padx=(4, 0))
        ctk.CTkButton(r5, text="Move", width=60, height=26,
            font=ctk.CTkFont(size=12), fg_color="transparent",
            hover_color=C["hover"], border_color=C["border"], border_width=1,
            text_color=C["subtext"], corner_radius=6,
            command=self._change_data_folder).pack(side="right", padx=4)

        ctk.CTkFrame(self.settings_panel, height=10, fg_color="transparent").pack()

    # ── Settings panel toggle ──

    def _toggle_settings_panel(self):
        cover = ctk.CTkFrame(self, fg_color=self.C["bg"], corner_radius=0)
        cover.place(x=0, y=52, relwidth=1, relheight=1)
        cover.lift()
        self.update_idletasks()

        if getattr(self, "_settings_open", False):
            self.settings_panel.pack_forget()
            if self.settings.get("filter_visible", True):
                self.scroll.pack_forget()
                self.filter_bar.pack(fill="x")
                self.scroll.pack(fill="both", expand=True)
            else:
                self.scroll.pack(fill="both", expand=True)
            self._settings_open = False
            self.gear_btn.lift()
        else:
            self.filter_bar.pack_forget()
            self.scroll.pack_forget()
            self.settings_panel.pack(fill="both", expand=True)
            self._settings_open = True
            self._gear_x_overlay.lift()

        self.update_idletasks()
        cover.destroy()


    def _toggle_filter_bar(self):
        visible = self.settings.get("filter_visible", True)
        cover = ctk.CTkFrame(self, fg_color=self.C["bg"], corner_radius=0)
        cover.place(x=0, y=52, relwidth=1, relheight=1)
        cover.lift()
        self.update_idletasks()
        if visible:
            self.filter_bar.pack_forget()
            self.settings["filter_visible"] = False
            self.filter_toggle_btn.configure(text="▶  Filter")
        else:
            self.scroll.pack_forget()
            self.filter_bar.pack(fill="x")
            self.scroll.pack(fill="both", expand=True)
            self.settings["filter_visible"] = True
            self.filter_toggle_btn.configure(text="▼  Filter")
        save_settings(self.settings)
        self.update_idletasks()
        cover.destroy()

    # ── Refresh ──

    def refresh(self):
        apps = ["All"] + get_all_app_names()
        tags = ["All"] + get_all_tags()
        self.app_menu.configure(values=apps)
        self.tag_menu.configure(values=tags)

        snapshots = load_snapshots()
        if self.app_filter_var.get() != "All":
            snapshots = [s for s in snapshots if s["app_name"] == self.app_filter_var.get()]
        if self.tag_filter_var.get() != "All":
            snapshots = [s for s in snapshots if s.get("tag") == self.tag_filter_var.get()]

        sort = self.sort_var.get()
        if sort == "newest":
            snapshots = sorted(snapshots, key=lambda s: s["timestamp"], reverse=True)
        elif sort == "by_app":
            snapshots = sorted(snapshots, key=lambda s: (s["app_name"], s["timestamp"]))
        elif sort == "by_date":
            snapshots = sorted(snapshots, key=lambda s: s["timestamp"].split("T")[0], reverse=True)

        total = len(load_snapshots())
        shown = len(snapshots)
        self.count_label.configure(text=f"{shown} of {total} snapshot{'s' if total != 1 else ''}")

        for widget in self.scroll.winfo_children():
            widget.destroy()

        if not snapshots:
            ctk.CTkLabel(
                self.scroll,
                text="No snapshots yet.\nPress the hotkey while working to capture your first one.",
                font=ctk.CTkFont(size=15), text_color=self.C["subtext"], justify="center"
            ).pack(expand=True, pady=60)
            return

        for snap in snapshots:
            SnapshotCard(self.scroll, snap, self.C, on_delete=self._delete_snapshot).pack(fill="x", padx=12, pady=(0, 6))

    def _delete_snapshot(self, snapshot_id):
        delete_snapshot(snapshot_id)
        self.refresh()

    def _on_sort_change(self, value):
        self.settings["sort_by"] = value
        save_settings(self.settings)
        self.refresh()

    def _on_filter_change(self, _=None):
        self.refresh()

    def _clear_filters(self):
        self.app_filter_var.set("All")
        self.tag_filter_var.set("All")
        self.refresh()

    # ── Settings actions ──

    def _apply_theme(self, value):
        new_theme = "dark" if value == "Dark" else "light"
        if new_theme == self.settings["theme"]:
            return
        self.settings["theme"] = new_theme
        save_settings(self.settings)
        self._restart_app()

    def _on_scale_change(self, value):
        pct = int(round(value / 0.1) * 10)
        self._scale_label.configure(text=f"{pct}%")
        self.settings["ui_scale"] = round(value, 1)
        save_settings(self.settings)
        if hasattr(self, "_scale_restart_job") and self._scale_restart_job:
            try:
                self.after_cancel(self._scale_restart_job)
            except Exception:
                pass
        self._scale_restart_job = self.after(600, self._restart_app)

    def _toggle_boot(self):
        if self._boot_var.get():
            add_to_startup()
        else:
            remove_from_startup()
        self.settings["run_on_boot"] = self._boot_var.get()
        save_settings(self.settings)

    def _start_hotkey_record(self):
        """Enter recording mode — next key combo pressed becomes the new hotkey."""
        self._recording_hotkey = True
        self._recorded_keys    = set()
        self._new_hotkey       = None
        self._hotkey_btn.configure(
            text="Press your combo...",
            fg_color=self.C["note_bg"],
            text_color=self.C["accent2"]
        )
        self._hotkey_save_btn.pack(side="right", padx=(0, 4))
        # Listen for keypress
        self.bind("<KeyPress>",   self._on_hotkey_keypress)
        self.bind("<KeyRelease>", self._on_hotkey_keyrelease)
        self.focus_set()

    def _on_hotkey_keypress(self, event):
        if not self._recording_hotkey:
            return
        self._recorded_keys.add(event.keysym.lower())
        # Build readable combo
        mods = []
        for mod in ["shift", "alt", "control"]:
            if mod in self._recorded_keys:
                mods.append(mod)
        others = [k for k in self._recorded_keys if k not in ["shift", "alt", "control", "alt_l", "alt_r", "shift_l", "shift_r", "control_l", "control_r"]]
        if others:
            combo = "+".join(mods + others)
            self._new_hotkey = combo
            self._hotkey_btn.configure(text=combo.upper())

    def _on_hotkey_keyrelease(self, event):
        if not self._recording_hotkey:
            return
        self._recorded_keys.discard(event.keysym.lower())

    def _save_hotkey(self):
        if not self._new_hotkey:
            return
        self.unbind("<KeyPress>")
        self.unbind("<KeyRelease>")
        self._recording_hotkey = False
        self._hotkey_save_btn.pack_forget()
        self.settings["hotkey"] = self._new_hotkey
        save_settings(self.settings)
        self._hotkey_btn.configure(
            text=self._new_hotkey.upper(),
            fg_color=self.C["tag_bg"],
            text_color=self.C["accent"]
        )
        self._restart_app()

    def _reset_hotkey(self):
        self._recording_hotkey = False
        self.unbind("<KeyPress>")
        self.unbind("<KeyRelease>")
        self._hotkey_save_btn.pack_forget()
        self.settings["hotkey"] = DEFAULT_SETTINGS["hotkey"]
        save_settings(self.settings)
        self._hotkey_btn.configure(
            text=DEFAULT_SETTINGS["hotkey"].upper(),
            fg_color=self.C["tag_bg"],
            text_color=self.C["accent"]
        )
        self._restart_app()

    def _restart_app(self):
        if getattr(sys, 'frozen', False):
            # Running as EXE — relaunch the EXE directly
            try:
                subprocess.Popen([sys.executable], creationflags=subprocess.DETACHED_PROCESS)
            except Exception:
                subprocess.Popen([sys.executable])
        else:
            exe      = sys.executable
            pythonw  = os.path.join(os.path.dirname(exe), "pythonw.exe")
            launcher = pythonw if os.path.exists(pythonw) else exe
            try:
                subprocess.Popen([launcher] + sys.argv, creationflags=subprocess.DETACHED_PROCESS)
            except Exception:
                subprocess.Popen([launcher] + sys.argv)
        os._exit(0)

    def _open_data_folder(self):
        d = get_data_dir() or DEFAULT_DATA_DIR
        os.makedirs(d, exist_ok=True)
        os.startfile(d)

    def _change_data_folder(self):
        import tkinter.filedialog as fd
        chosen = fd.askdirectory(title="Choose new data folder", initialdir=get_data_dir() or DEFAULT_DATA_DIR)
        if chosen:
            set_data_dir(chosen)
            self.refresh()

    def show(self):
        self.deiconify()
        self.lift()
        self.focus_force()
        self.refresh()

    def hide(self):
        self.withdraw()


# ─────────────────────────────────────────────────────────
# FOCUS MONITOR
# ─────────────────────────────────────────────────────────

class FocusMonitor:
    def __init__(self, on_recall):
        self.on_recall     = on_recall
        self.last_app      = None
        self.closed_apps   = set()
        self.known_pids    = {}
        self.skip_next_app = None
        self._running      = True

    def start(self):
        threading.Thread(target=self._loop, daemon=True).start()

    def skip_recall_for(self, app_name):
        self.skip_next_app = app_name.lower()

    def _is_our_app(self, app_name):
        if not app_name:
            return True
        n = app_name.lower()
        return any(x in n for x in ["where_was_i", "pythonw", "python"])

    def _app_is_running(self, app_name):
        target = app_name.lower() + ".exe"
        for proc in psutil.process_iter(["name"]):
            try:
                if proc.info["name"] and proc.info["name"].lower() == target:
                    return True
            except Exception:
                pass
        return False

    def _loop(self):
        while self._running:
            try:
                app_name, _ = get_active_window()

                for name in list(self.known_pids.keys()):
                    if not self._app_is_running(name):
                        self.closed_apps.add(name)
                        del self.known_pids[name]

                if not app_name or self._is_our_app(app_name):
                    time.sleep(1)
                    continue

                key = app_name.lower()
                if key not in self.known_pids:
                    self.known_pids[key] = True

                if app_name != self.last_app:
                    self.last_app = app_name
                    if key in self.closed_apps:
                        self.closed_apps.discard(key)
                        if self.skip_next_app == key:
                            self.skip_next_app = None
                        else:
                            snapshot = get_last_snapshot_for_app(app_name)
                            if snapshot and should_recall(snapshot):
                                self.on_recall(snapshot)

            except Exception:
                pass
            time.sleep(1)

    def stop(self):
        self._running = False


# ─────────────────────────────────────────────────────────
# FIRST RUN WIZARD
# ─────────────────────────────────────────────────────────

class FirstRunWindow(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.completed  = False
        self.chosen_dir = DEFAULT_DATA_DIR

        ctk.set_appearance_mode("dark")
        self.geometry("480x400")
        self.resizable(False, False)
        self.overrideredirect(True)
        self.configure(fg_color="#080c10")
        self._center()
        self._build()
        self.after(200, lambda: set_window_icon(self))

    def _center(self):
        self.update_idletasks()
        x = (self.winfo_screenwidth()  - 480) // 2
        y = (self.winfo_screenheight() - 400) // 2
        self.geometry(f"480x400+{x}+{y}")

    def _build(self):
        C = THEMES["dark"]

        ctk.CTkLabel(self, text="Where Was I?",
            font=ctk.CTkFont(family="Georgia", size=26, weight="bold"),
            text_color=C["text"]).pack(pady=(6, 4))
        ctk.CTkLabel(self,
            text="Your context, always remembered.\nCapture where you left off in any app.",
            font=ctk.CTkFont(size=15), text_color=C["subtext"], justify="center").pack(pady=(0, 24))

        folder_frame = ctk.CTkFrame(self, fg_color=C["card"],
            border_color=C["border"], border_width=1, corner_radius=8)
        folder_frame.pack(fill="x", padx=32)

        ctk.CTkLabel(folder_frame, text="Data folder",
            font=ctk.CTkFont(size=13, weight="bold"),
            text_color=C["subtext"]).pack(anchor="w", padx=14, pady=(10, 2))

        path_row = ctk.CTkFrame(folder_frame, fg_color="transparent")
        path_row.pack(fill="x", padx=14, pady=(0, 10))

        self.path_label = ctk.CTkLabel(path_row, text=self.chosen_dir,
            font=ctk.CTkFont(size=13), text_color=C["text"],
            anchor="w", wraplength=320)
        self.path_label.pack(side="left", fill="x", expand=True)

        ctk.CTkButton(path_row, text="Browse", width=72, height=28,
            font=ctk.CTkFont(size=13), fg_color="transparent",
            hover_color=C["hover"], border_color=C["border"], border_width=1,
            text_color=C["accent"], corner_radius=6,
            command=self._browse).pack(side="right")

        ctk.CTkLabel(self, text="You can always find and back up your notes here.",
            font=ctk.CTkFont(size=12), text_color=C["subtext"]).pack(pady=(8, 0))

        ctk.CTkButton(self, text="Get Started", width=200, height=44,
            font=ctk.CTkFont(size=15, weight="bold"),
            fg_color=C["accent"], hover_color="#3b82f6",
            text_color="#ffffff", corner_radius=8,
            command=self._finish).pack(pady=(20, 0))

    def _browse(self):
        import tkinter.filedialog as fd
        chosen = fd.askdirectory(title="Choose where to store your data",
                                 initialdir=self.chosen_dir)
        if chosen:
            self.chosen_dir = chosen
            self.path_label.configure(text=chosen)

    def _finish(self):
        set_data_dir(self.chosen_dir)
        add_to_startup()
        self.completed = True
        self.quit()
        self.destroy()


# ─────────────────────────────────────────────────────────
# MAIN APP
# ─────────────────────────────────────────────────────────

class WhereWasIApp:
    def __init__(self):
        self.settings       = load_settings()
        self.root           = None
        self.dashboard      = None
        self.capture_win    = None
        self._tray          = None

    def run(self):
        ctk.set_appearance_mode("dark" if self.settings["theme"] == "dark" else "light")
        ctk.set_default_color_theme("blue")

        scale = float(self.settings.get("ui_scale", 1.0))
        ctk.set_widget_scaling(scale)
        ctk.set_window_scaling(scale)

        if get_data_dir() is None:
            wizard = FirstRunWindow()
            wizard.mainloop()
            if not wizard.completed:
                return
            self.settings = load_settings()

        self.root = ctk.CTk()
        self.root.withdraw()

        self.dashboard = DashboardWindow(self.root, self.settings)
        self.root.after(300, self.dashboard.show)

        self.monitor = FocusMonitor(on_recall=self._on_recall)
        self.monitor.start()

        self._register_hotkey()
        threading.Thread(target=self._run_tray, daemon=True).start()
        self.root.mainloop()

    def _register_hotkey(self):
        try:
            keyboard.add_hotkey(self.settings["hotkey"], self._on_hotkey, suppress=False)
        except Exception as e:
            print(f"Could not register hotkey: {e}")

    def _on_hotkey(self):
        app_name, window_title = get_active_window()
        self.root.after(0, self._open_capture, app_name, window_title)

    def _open_capture(self, app_name=None, window_title=None):
        if self.capture_win and self.capture_win.winfo_exists():
            self.capture_win.focus_force()
            return
        app_name     = app_name     or "Unknown App"
        window_title = window_title or ""
        if any(x in app_name.lower() for x in ["pythonw", "python", "where_was_i"]):
            app_name = "Unknown App"
        self.capture_win = CaptureWindow(
            self.root, app_name, window_title,
            self.settings["theme"], on_saved=self._on_snapshot_saved
        )

    def _on_snapshot_saved(self, snapshot):
        self.monitor.skip_recall_for(snapshot["app_name"])
        clear_acknowledgement_for_app(snapshot["app_name"])
        try:
            if self.dashboard and self.dashboard.state() == "normal":
                self.dashboard.refresh()
        except Exception:
            pass

    def _on_recall(self, snapshot):
        self.root.after(0, self._show_recall, snapshot)

    def _show_recall(self, snapshot):
        if hasattr(self, "_recall_popup") and self._recall_popup:
            try:
                if self._recall_popup.winfo_exists():
                    self._recall_popup.destroy()
            except Exception:
                pass
        self._recall_popup = RecallPopup(self.root, snapshot, self.settings["theme"])

    def _run_tray(self):
        self._tray = pystray.Icon(
            "WhereWasI", APP_ICON, "Where Was I?",
            pystray.Menu(
                pystray.MenuItem("Open Dashboard",
                    lambda i, it: self.root.after(0, self.dashboard.show), default=True),
                pystray.MenuItem("Capture Now",
                    lambda i, it: self.root.after(0, self._open_capture)),
                pystray.Menu.SEPARATOR,
                pystray.MenuItem("Quit", lambda i, it: os._exit(0)),
            )
        )
        self._tray.run()


# ─────────────────────────────────────────────────────────
# ENTRY POINT
# ─────────────────────────────────────────────────────────

if __name__ == "__main__":
    WhereWasIApp().run()
