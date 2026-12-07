"""Updating ImageNotes from its GitHub releases: check, download, replace the exe.

The same shape as the BackupTool and PZ Updater updaters: the newest release is
read from the GitHub API, the asset is downloaded next to the old exe, its
checksum is verified and a small batch script swaps the files after the app
quits. A rollback puts the old exe back when the new build does not start.
"""

from __future__ import annotations

import datetime
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path
from typing import Callable, Optional

from . import config

APP_VERSION = config.VERSION
RELEASES_API = config.RELEASES_API
EXE_NAME = config.APP_EXE_NAME
USER_AGENT = f"{config.APP_NAME}/{APP_VERSION}"
NEWLINE_CRLF = chr(13) + chr(10)

ProgressFn = Callable[[int, int], None]


class UpdaterError(Exception):
    """The update could not be prepared; the message is shown to the user"""


# --- release metadata -----------------------------------------------------

def version_key(name) -> list:
    return [int(x) for x in re.findall(r"\d+", str(name or ""))]


def is_newer(version) -> bool:
    """True when `version` is newer than the running build"""
    theirs, ours = version_key(version), version_key(APP_VERSION)
    if not theirs:
        return False
    size = max(len(theirs), len(ours))
    return (theirs + [0] * (size - len(theirs))) > (ours + [0] * (size - len(ours)))


def parse_release(data, exe_name: str = EXE_NAME) -> Optional[dict]:
    """{'version', 'exe', 'sha256', 'notes', 'page'} from the GitHub answer, or None"""
    version = str((data or {}).get("tag_name") or "").strip().lstrip("vV")
    if not version_key(version):
        return None
    assets = {}
    for asset in (data or {}).get("assets") or []:
        name = str(asset.get("name") or "").strip().lower()
        url = asset.get("browser_download_url")
        if name and url:
            assets[name] = url
    exe = assets.get(exe_name.lower())
    if not exe:
        return None
    return {
        "version": version,
        "exe": exe,
        "sha256": assets.get(exe_name.lower() + ".sha256"),
        "notes": str((data or {}).get("body") or ""),
        "page": str((data or {}).get("html_url") or config.PROJECT_URL + "/releases/latest"),
    }


def fetch_latest_release(timeout: float = 15.0) -> Optional[dict]:
    request = urllib.request.Request(
        RELEASES_API,
        headers={"Accept": "application/vnd.github+json", "User-Agent": USER_AGENT},
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return parse_release(json.loads(response.read().decode("utf-8")))


def available_update(timeout: float = 15.0) -> Optional[dict]:
    """A release worth installing, or None; no network gives None too"""
    try:
        release = fetch_latest_release(timeout=timeout)
    except (OSError, ValueError):
        return None
    if not release or not is_newer(release.get("version")):
        return None
    return release


# --- download -------------------------------------------------------------

def update_dir() -> Path:
    base = Path(os.environ.get("LOCALAPPDATA") or tempfile.gettempdir())
    return base / config.APP_NAME / "update"


def start_marker() -> Path:
    return update_dir() / "started.txt"


def failure_marker() -> Path:
    return update_dir() / "failed.txt"


def write_start_marker() -> None:
    """Proof the build came up: the swap script waits for this file"""
    try:
        update_dir().mkdir(parents=True, exist_ok=True)
        start_marker().write_text(
            f"{APP_VERSION} {datetime.datetime.now():%Y-%m-%dT%H:%M:%S}", encoding="utf-8"
        )
    except OSError:
        pass


def failed_version() -> Optional[str]:
    try:
        return failure_marker().read_text(encoding="utf-8").strip() or None
    except OSError:
        return None


def clear_failed() -> None:
    try:
        failure_marker().unlink()
    except OSError:
        pass


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _fetch_text(url: str, timeout: float = 30.0) -> str:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read().decode("utf-8", "replace")


def download_asset(url: str, dest: Path, sha256_url: Optional[str] = None,
                   progress: Optional[ProgressFn] = None, timeout: float = 300.0) -> Path:
    """Download a release asset, verify the checksum and that it is an exe"""
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(dest.name + ".part")
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response, open(tmp, "wb") as handle:
            total = int(response.headers.get("Content-Length") or 0)
            done = 0
            while True:
                chunk = response.read(256 * 1024)
                if not chunk:
                    break
                handle.write(chunk)
                done += len(chunk)
                if progress is not None:
                    progress(done, total)
        if sha256_url:
            expected = (_fetch_text(sha256_url).split() or [""])[0].strip().lower()
            if len(expected) == 64 and file_sha256(tmp) != expected:
                raise UpdaterError("Pobrany plik jest uszkodzony (niezgodny checksum).")
        with open(tmp, "rb") as handle:
            if handle.read(2) != b"MZ":
                raise UpdaterError("Pobrany plik nie jest programem (.exe).")
        os.replace(tmp, dest)
    except UpdaterError:
        raise
    except OSError as exc:
        raise UpdaterError(f"Pobieranie nie powiodło się: {exc}") from exc
    finally:
        try:
            if tmp.exists():
                tmp.unlink()
        except OSError:
            pass
    return dest


def download_update(release: dict, progress: Optional[ProgressFn] = None) -> Path:
    version = re.sub(r"[^0-9A-Za-z._-]", "", str(release.get("version") or ""))
    if not version:
        raise UpdaterError("Nieprawidłowy numer wersji w wydaniu.")
    dest = update_dir() / f"{config.APP_NAME}-{version}.exe"
    return download_asset(release["exe"], dest, release.get("sha256"), progress=progress)


# --- swapping the exe -----------------------------------------------------

def app_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def can_self_update() -> bool:
    """Only a packaged Windows build can replace itself"""
    return app_frozen() and os.name == "nt"


def app_exe_path() -> Path:
    return Path(sys.executable if app_frozen() else __file__).resolve()


SELF_UPDATE_SCRIPT = NEWLINE_CRLF.join([
    "@echo off",
    "setlocal",
    'set "TARGET={target}"',
    'set "NEW={new}"',
    'set "OLD={old}"',
    'set "MARKER={marker}"',
    'set "FAILED={failed}"',
    'set "_MEIPASS2="',
    'set "_PYI_APPLICATION_HOME_DIR="',
    'set "_PYI_PARENT_PROCESS_LEVEL="',
    'powershell -NoProfile -WindowStyle Hidden -Command "Wait-Process -Id {pid} '
    '-ErrorAction SilentlyContinue" 2>nul',
    "set /a tries=0",
    ":move",
    'copy /y "%TARGET%" "%OLD%" >nul 2>&1',
    'move /y "%NEW%" "%TARGET%" >nul 2>&1',
    "if not errorlevel 1 goto start",
    "set /a tries+=1",
    "if %tries% geq 20 exit /b 1",
    "ping -n 2 127.0.0.1 >nul",
    "goto move",
    ":start",
    'del /q "%MARKER%" >nul 2>&1',
    'start "" "%TARGET%"',
    'powershell -NoProfile -WindowStyle Hidden -Command "for($i=0;$i -lt 120;$i++)'
    "{{ Start-Sleep -Milliseconds 500; if(Test-Path '{marker}'){{ "
    "if((Get-Content -Raw '{marker}').Contains('{version} ')){{ exit 0 }} }} }}; exit 1\"",
    "if not errorlevel 1 goto done",
    'copy /y "%OLD%" "%TARGET%" >nul 2>&1',
    'echo {version}> "%FAILED%"',
    'start "" "%TARGET%"',
    ":done",
    "",
])


def launch_self_update(new_exe: Path, version: str, target: Optional[Path] = None) -> Path:
    """Start the swap script; the caller has to quit right after"""
    if not can_self_update():
        raise UpdaterError("Podmiana pliku działa tylko w wersji spakowanej (.exe).")
    target = Path(target or app_exe_path())
    wanted = re.sub(r"[^0-9A-Za-z._-]", "", str(version)) or APP_VERSION
    script = SELF_UPDATE_SCRIPT.format(
        target=target, new=Path(new_exe).resolve(), pid=os.getpid(),
        old=str(target) + ".old", marker=start_marker(), failed=failure_marker(),
        version=wanted,
    )
    update_dir().mkdir(parents=True, exist_ok=True)
    batch = update_dir() / "apply_update.bat"
    batch.write_text(script, encoding="utf-8", newline="")
    # A _MEIPASS2 inherited from another build would point at a folder that goes away
    env = {k: v for k, v in os.environ.items()
           if k != "_MEIPASS2" and not k.startswith("_PYI")}
    flags = 0x08000000 | 0x00000200 if os.name == "nt" else 0   # NO_WINDOW | NEW_GROUP
    subprocess.Popen(["cmd.exe", "/c", str(batch)], creationflags=flags, close_fds=True,
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, env=env)
    return batch
