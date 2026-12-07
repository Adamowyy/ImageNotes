"""Paths, user settings and build-time constants; portable next to the exe"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

APP_NAME = "ImageNotes"
VERSION = "1.1.1"

# Where the self-updater looks for a newer build
GITHUB_REPO = "Adamowyy/ImageNotes"
PROJECT_URL = f"https://github.com/{GITHUB_REPO}"
RELEASES_API = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"
APP_EXE_NAME = f"{APP_NAME}.exe"

# Author: signature in source, UI, saved-file metadata and exe properties
AUTHOR = "Adam Warzecha"
YEAR = "2026"
COPYRIGHT = f"Copyright (c) {YEAR} {AUTHOR}"
AUTHOR_LINE = f"\u00a9 {YEAR} {AUTHOR}"
AUTHOR_CREDIT = f"by {AUTHOR}"          # "by Adam Warzecha" in the window title

# Written into every saved file (PNG tEXt, JPEG comment); PNG tEXt is Latin-1
IMAGE_METADATA = {
    "Author": AUTHOR,
    "Artist": AUTHOR,
    "Copyright": COPYRIGHT,
    "Software": f"{APP_NAME} {VERSION}",
    "Source": f"{APP_NAME} - {AUTHOR}",
    "Description": f"{APP_NAME} - image annotation by {AUTHOR}",
}


def _is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def _is_writable(folder: Path) -> bool:
    try:
        probe = folder / ".imagenotes_write_test"
        probe.write_text("x", encoding="utf-8")
        probe.unlink()
        return True
    except Exception:
        return False


def _data_root() -> Path:
    """Directory holding user data (workspace + settings)"""
    if _is_frozen():
        exe_dir = Path(sys.executable).resolve().parent
        if _is_writable(exe_dir):
            return exe_dir
        fallback = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / APP_NAME
        try:
            fallback.mkdir(parents=True, exist_ok=True)
        except Exception:
            pass
        return fallback
    return Path(__file__).resolve().parent.parent


def _assets_root() -> Path:
    """Icon directory: the PyInstaller unpack dir in a frozen build"""
    bundle = getattr(sys, "_MEIPASS", None)
    if bundle:
        return Path(bundle) / "assets"
    return PROJECT_ROOT / "assets"


APP_ROOT = _data_root()
PROJECT_ROOT = APP_ROOT          # kept for older references
ASSETS_DIR = _assets_root()
FROZEN = _is_frozen()

# Scratch dir: the baked image lands here, overwritten on every edit
WORKSPACE_DIR = PROJECT_ROOT / "workspace"
THUMBS_DIR = WORKSPACE_DIR / ".thumbs"
# Clean copy of the image without annotations, so notes stay editable once the
# original file is gone
BASE_DIR = WORKSPACE_DIR / ".base"

SETTINGS_FILE = PROJECT_ROOT / "settings.json"

# Suffixes QImage decodes natively
IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff", ".gif"}

# PNG quality is inverted: higher means less zlib compression, faster and bigger
# Measured on a 10234x8314 map: PNG 85 ~6 s/145 MB, JPEG 92 ~1.1 s/21 MB
SAVE_FORMAT = "PNG"            # "PNG" (lossless, sharp text) or "JPEG" (much faster)
SAVE_QUALITY = 85              # PNG: 85 ~ 6 s/145 MB · JPEG: 92 ~ 1.1 s/21 MB
SAVE_SUFFIX = ".png" if SAVE_FORMAT.upper() == "PNG" else ".jpg"

AUTOSAVE_DELAY_MS = 2000       # debounce after the last edit
THUMB_PX = 320                 # longest side of the recent-images thumbnail
PYRAMID_MIN_PX = 1024          # mipmap levels are built until the longest side drops below this

# Qt 6 refuses images over 256 MB, and the 10234x8314 map needs 325 MB
QIMAGE_ALLOC_LIMIT_MB = 4096

# --- Tool defaults --------------------------------------------------------
DEFAULT_COLOR = "#ff2d2d"
DEFAULT_WIDTH = 10             # line width in image px
DEFAULT_TEXT_SIZE = 72         # font size in image px
DEFAULT_ANGLE = 0

PALETTE = ["#ff2d2d", "#ffd400", "#2bff5a", "#2ba7ff", "#ffffff", "#111111"]

DEFAULTS = {
    "tool": "select",
    "color": DEFAULT_COLOR,
    "width": DEFAULT_WIDTH,
    "text_size": DEFAULT_TEXT_SIZE,
    "angle": DEFAULT_ANGLE,
    "window": [1500, 950],
    "session": {},          # last image + zoom + centre, reopened on start
}


def ensure_dirs() -> None:
    """Create the working directories (safe to call repeatedly)"""
    WORKSPACE_DIR.mkdir(parents=True, exist_ok=True)
    THUMBS_DIR.mkdir(parents=True, exist_ok=True)
    BASE_DIR.mkdir(parents=True, exist_ok=True)
    ASSETS_DIR.mkdir(parents=True, exist_ok=True)


def load_settings() -> dict:
    """Read settings.json, filling in every missing key with its default"""
    data = dict(DEFAULTS)
    try:
        if SETTINGS_FILE.exists():
            raw = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                data.update(raw)
    except Exception:
        # Broken settings must not stop the app from starting
        pass
    return data


def save_settings(data: dict) -> None:
    """Write the settings; a failed write is not fatal"""
    try:
        SETTINGS_FILE.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    except Exception:
        pass
