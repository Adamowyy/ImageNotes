"""File store: working paths, annotation sidecar, thumbnails and recent list"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QImage, QImageReader, QPixmap

from . import config

# Without this Qt refuses images over 256 MB (see config)
QImageReader.setAllocationLimit(config.QIMAGE_ALLOC_LIMIT_MB)


# --- paths ----------------------------------------------------------------

def slug_for(source: Path) -> str:
    """Stable id for a source file (name + hash of the path)"""
    try:
        raw = str(Path(source).resolve()).lower()
    except Exception:
        raw = str(source).lower()
    digest = hashlib.sha1(raw.encode("utf-8", "replace")).hexdigest()[:8]
    stem = re.sub(r"[^0-9A-Za-z._-]+", "_", Path(source).stem)[:48].strip("_") or "image"
    return f"{stem}-{digest}"


def work_path(source: Path) -> Path:
    return config.WORKSPACE_DIR / f"{slug_for(source)}{config.SAVE_SUFFIX}"


def sidecar_path(source: Path) -> Path:
    return config.WORKSPACE_DIR / f"{slug_for(source)}.json"


def thumb_path(source: Path) -> Path:
    return config.THUMBS_DIR / f"{slug_for(source)}.png"


def base_path(key: str, suffix: Optional[str] = None) -> Path:
    """Clean copy of the image (no annotations) belonging to one project key"""
    return config.BASE_DIR / f"{key}{suffix or config.SAVE_SUFFIX}"


def find_base(key: str) -> Optional[Path]:
    """The stored clean copy of a project, whatever format it was kept in"""
    try:
        for path in sorted(config.BASE_DIR.glob(f"{key}.*")):
            if path.suffix.lower() in config.IMAGE_SUFFIXES:
                return path
    except OSError:
        pass
    return None


def _same_folder(left: Path, right: Path) -> bool:
    try:
        return Path(left).resolve() == Path(right).resolve()
    except Exception:
        return False


def project_key(path: Path) -> Optional[str]:
    """Key of the workspace project a file belongs to, or None.

    A baked image sitting in the workspace is a project of its own: its stem is
    the key and the sidecar next to it holds the editable notes. Without this,
    opening such a file produced a brand new key, so the old notes stayed
    unselectable pixels instead of objects.
    """
    path = Path(path)
    if path.suffix.lower() not in config.IMAGE_SUFFIXES:
        return None
    if not _same_folder(path.parent, config.WORKSPACE_DIR):
        return None
    if path.stem.startswith(".") or path.stem.endswith(".base"):
        return None
    if not (config.WORKSPACE_DIR / f"{path.stem}.json").exists():
        return None
    return path.stem


# --- sidecar --------------------------------------------------------------

def read_sidecar(sidecar: Path) -> dict:
    """Whole sidecar payload; a missing or corrupt file gives an empty dict"""
    try:
        if not sidecar.exists():
            return {}
        raw = json.loads(sidecar.read_text(encoding="utf-8"))
        return raw if isinstance(raw, dict) else {}
    except Exception:
        return {}


def read_annotations(sidecar: Path) -> List[dict]:
    """Raw annotation dicts; a missing or corrupt file gives an empty list"""
    raw = read_sidecar(sidecar)
    items = raw.get("annotations")
    if not isinstance(items, list):
        return []
    return [d for d in items if isinstance(d, dict)]


def read_baked(sidecar: Path) -> Optional[bool]:
    """True when the working copy has the notes burned in; None for old sidecars"""
    value = read_sidecar(sidecar).get("baked")
    return value if isinstance(value, bool) else None


def drop_base(key: str) -> None:
    """Delete the separate clean copy: since 1.1.2 the working file is clean itself"""
    try:
        for path in config.BASE_DIR.glob(f"{key}.*"):
            if path.suffix.lower() in config.IMAGE_SUFFIXES:
                path.unlink(missing_ok=True)
    except OSError:
        pass


def write_sidecar(sidecar: Path, source: Optional[Path], annotations: List[dict], key: str,
                  title: str = "", baked: bool = False) -> None:
    """Write the sidecar; an existing title survives a save that does not pass one"""
    previous = read_sidecar(sidecar)
    payload = {
        "key": key,
        "source": str(source) if source else "",
        "title": title or str(previous.get("title") or ""),
        "baked": bool(baked),
        "saved_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "count": len(annotations),
        "annotations": annotations,
    }
    sidecar.parent.mkdir(parents=True, exist_ok=True)
    tmp = sidecar.with_name(sidecar.name + ".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, sidecar)


def update_sidecar_fields(sidecar: Path, **fields) -> bool:
    """Patch single keys in an existing sidecar, keeping the annotation list"""
    payload = read_sidecar(sidecar)
    if not payload:
        return False
    payload.update(fields)
    tmp = sidecar.with_name(sidecar.name + ".tmp")
    try:
        tmp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, sidecar)
        return True
    except OSError:
        return False


# --- thumbnails -----------------------------------------------------------

def write_thumbnail(img: QImage, dest: Path) -> bool:
    """Write a thumbnail (longest side THUMB_PX). False when it could not be written"""
    try:
        if img.isNull():
            return False
        scaled = img.scaled(
            QSize(config.THUMB_PX, config.THUMB_PX),
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = dest.with_name(dest.name + ".tmp")
        if not scaled.save(str(tmp), "PNG", 80):
            return False
        os.replace(tmp, dest)
        return True
    except Exception:
        return False


_thumb_cache: Dict[str, Tuple[float, QPixmap]] = {}


def thumb_pixmap(entry: "RecentEntry", reffresh: bool = False) -> Optional[QPixmap]:
    """Thumbnail of a recent entry (cached by the file's modification time)"""
    key = entry.key
    try:
        stamp = entry.thumb.stat().st_mtime if entry.thumb.exists() else 0.0
        cached = _thumb_cache.get(key)
        if cached and cached[0] == stamp and not reffresh:
            return cached[1]
        pm = QPixmap(str(entry.thumb)) if entry.thumb.exists() else None
        if pm is None or pm.isNull():
            pm = _thumbnail_from_work(entry.work)
        if pm is None or pm.isNull():
            return None
        _thumb_cache[key] = (stamp, pm)
        return pm
    except Exception:
        return None


def _thumbnail_from_work(work: Path) -> Optional[QPixmap]:
    """Fallback thumbnail that avoids decoding the whole (10k+) image"""
    try:
        if not work.exists():
            return None
        reader = QImageReader(str(work))
        reader.setAutoTransform(True)
        size = reader.size()
        if size.isValid() and size.width() > 0 and size.height() > 0:
            scale = config.THUMB_PX / float(max(size.width(), size.height()))
            reader.setScaledSize(QSize(max(1, int(size.width() * scale)), max(1, int(size.height() * scale))))
        img = reader.read()
        return QPixmap.fromImage(img) if not img.isNull() else None
    except Exception:
        return None


# --- recent list ----------------------------------------------------------

def _pretty_key(key: str) -> str:
    """'Solo-000c920f' -> 'Solo': the path hash is noise in the panel"""
    return re.sub(r"-[0-9a-f]{8}(?=-kopia(?:-\d+)?$|$)", "", str(key)) or str(key)


@dataclass
class RecentEntry:
    key: str
    source: Optional[Path]
    work: Path
    sidecar: Path
    thumb: Path
    saved_at: str
    mtime: float
    title: str = ""
    baked: bool = False          # the working image carries burned-in notes

    @property
    def display_name(self) -> str:
        if self.title:
            return self.title
        if self.source and self.source.exists():
            return self.source.name
        return _pretty_key(self.key)

    @property
    def stem(self) -> str:
        """Name without the extension, used as the default in a rename dialog"""
        return Path(self.display_name).stem or self.display_name

    @property
    def folder(self) -> Path:
        return self.source.parent if self.source else self.work.parent

    @property
    def base(self) -> Path:
        return find_base(self.key) or base_path(self.key)

    @property
    def has_clean_base(self) -> bool:
        """A copy of the image without burned-in notes exists"""
        return find_base(self.key) is not None or (self.source is not None and self.source.exists())

    @property
    def open_target(self) -> Path:
        """What we actually open: the source, or the baked image once it is gone"""
        if self.source and self.source.exists():
            return self.source
        return self.work


def entry_for_key(key: str) -> Optional[RecentEntry]:
    return _entry_from_sidecar(config.WORKSPACE_DIR / f"{key}.json")


def _entry_from_sidecar(path: Path) -> Optional[RecentEntry]:
    raw = read_sidecar(path)
    if not raw:
        return None
    key = str(raw.get("key") or path.stem)
    source_raw = raw.get("source") or ""
    source = Path(source_raw) if source_raw else None
    work = config.WORKSPACE_DIR / f"{key}{config.SAVE_SUFFIX}"
    entry = RecentEntry(
        key=key,
        source=source,
        work=work,
        sidecar=path,
        thumb=config.THUMBS_DIR / f"{key}.png",
        saved_at=str(raw.get("saved_at") or ""),
        mtime=path.stat().st_mtime,
        title=str(raw.get("title") or ""),
    )
    entry.baked = bool(raw.get("baked")) or not entry.has_clean_base
    return entry


def recent_entries(limit: int = 10) -> List[RecentEntry]:
    """Recently edited images, newest first"""
    entries: List[RecentEntry] = []
    try:
        files = sorted(config.WORKSPACE_DIR.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
    except Exception:
        return entries
    for path in files[: max(1, limit * 3)]:
        entry = _entry_from_sidecar(path)
        if entry is not None:
            entries.append(entry)
        if len(entries) >= limit:
            break
    return entries


def last_entry() -> Optional[RecentEntry]:
    items = recent_entries(1)
    return items[0] if items else None


def entry_for_file(path: Path) -> RecentEntry:
    """Entry describing `path`, be it an original file or a workspace image"""
    path = Path(path)
    key = project_key(path)
    if key is not None:
        entry = entry_for_key(key)
        if entry is not None:
            return entry
        return RecentEntry(
            key=key, source=None, work=path,
            sidecar=config.WORKSPACE_DIR / f"{key}.json",
            thumb=config.THUMBS_DIR / f"{key}.png", saved_at="", mtime=0.0,
        )
    key = slug_for(path)
    return RecentEntry(
        key=key, source=path, work=work_path(path), sidecar=sidecar_path(path),
        thumb=thumb_path(path), saved_at="", mtime=0.0,
    )


# --- entry management -----------------------------------------------------

def rename_entry(entry: RecentEntry, title: str) -> bool:
    """Rename the project shown in the panel; the files on disk keep their names"""
    title = (title or "").strip()
    if not title or not entry.sidecar.exists():
        return False
    if not update_sidecar_fields(entry.sidecar, title=title):
        return False
    entry.title = title
    return True


def _free_key(base: str) -> str:
    candidate, index = base, 2
    while (config.WORKSPACE_DIR / f"{candidate}.json").exists() or \
            (config.WORKSPACE_DIR / f"{candidate}{config.SAVE_SUFFIX}").exists():
        candidate = f"{base}-{index}"
        index += 1
    return candidate


def duplicate_entry(entry: RecentEntry, title: str = "") -> Optional[RecentEntry]:
    """Clone a project: the same image and notes under a new key"""
    if not entry.sidecar.exists():
        return None
    new_key = _free_key(f"{entry.key}-kopia")
    new_work = config.WORKSPACE_DIR / f"{new_key}{config.SAVE_SUFFIX}"
    new_sidecar = config.WORKSPACE_DIR / f"{new_key}.json"
    new_thumb = config.THUMBS_DIR / f"{new_key}.png"
    try:
        config.ensure_dirs()
        if entry.work.exists():
            shutil.copy2(entry.work, new_work)
        raw = read_sidecar(entry.sidecar)
        raw["key"] = new_key
        raw["title"] = (title or "").strip() or f"{entry.stem} (kopia)"
        raw["saved_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
        new_sidecar.write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")
        if entry.thumb.exists():
            shutil.copy2(entry.thumb, new_thumb)
        source_base = find_base(entry.key)
        if source_base is not None:
            shutil.copy2(source_base, base_path(new_key, source_base.suffix))
    except OSError:
        return None
    return entry_for_key(new_key)


def delete_entry(entry: RecentEntry) -> List[str]:
    """Remove every file of a project; returns the names that were deleted"""
    removed: List[str] = []
    for path in (entry.work, entry.sidecar, entry.thumb, entry.base):
        try:
            if path.exists():
                path.unlink()
                removed.append(path.name)
        except OSError:
            pass
    _thumb_cache.pop(entry.key, None)
    return removed


def cleanup_temp_files() -> int:
    """Removes .tmp files orphaned by an interrupted write"""
    removed = 0
    for folder in (config.WORKSPACE_DIR, config.THUMBS_DIR, config.BASE_DIR):
        try:
            for path in folder.glob("*.tmp"):
                try:
                    path.unlink()
                    removed += 1
                except OSError:
                    pass
        except OSError:
            pass
    return removed
