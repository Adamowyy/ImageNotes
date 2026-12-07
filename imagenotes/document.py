"""Document, mipmap pyramid, background loader and autosave"""

from __future__ import annotations

import math
import os
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from PySide6.QtCore import QObject, QSize, QThread, Qt, Signal
from PySide6.QtGui import QColor, QImage, QImageReader, QImageWriter, QPainter

from . import config, storage
from .annotations import Annotation, render_annotations

# Without this Qt refuses images over 256 MB (see config)
QImageReader.setAllocationLimit(config.QIMAGE_ALLOC_LIMIT_MB)


def _read_image(path: Path) -> QImage:
    """Reads an image as ARGB32 or raises"""
    reader = QImageReader(str(path))
    reader.setAutoTransform(True)
    img = reader.read()
    if img.isNull():
        raise RuntimeError(f"Nie mogę odczytać obrazu ({reader.errorString()})")
    if img.format() != QImage.Format.Format_ARGB32:
        img = img.convertToFormat(QImage.Format.Format_ARGB32)
    return img


def _write_image(buffer: QImage, path: Path) -> bool:
    """Writes the image and stamps the author into its metadata"""
    writer = QImageWriter(str(path), config.SAVE_FORMAT.encode("ascii"))
    writer.setQuality(config.SAVE_QUALITY)
    for key, value in config.IMAGE_METADATA.items():
        writer.setText(key, value)
    if writer.write(buffer):
        return True
    return buffer.save(str(path), config.SAVE_FORMAT, config.SAVE_QUALITY)


class Document:
    """Open image: the clean base level, the mipmap pyramid and the annotation list"""

    def __init__(self, source: Path, base: QImage, annotations: Optional[List[Annotation]] = None,
                 entry: Optional[storage.RecentEntry] = None, flat: bool = False):
        entry = entry or storage.entry_for_file(Path(source))
        self.entry = entry
        self.source = Path(entry.source) if entry.source else Path(source)
        self.key = entry.key
        self.work = entry.work
        self.sidecar = entry.sidecar
        self.thumb = entry.thumb
        self.base = base
        self.annotations: List[Annotation] = annotations or []
        self.levels: List[QImage] = [base]
        self.flat = flat              # base carries burned-in notes, no clean copy
        self.dirty = False
        self.saved_at: float = 0.0
        self.loaded_at: float = time.time()

    @property
    def title(self) -> str:
        return self.entry.display_name

    # --- image geometry --------------------------------------------------
    @property
    def width(self) -> int:
        return self.base.width()

    @property
    def height(self) -> int:
        return self.base.height()

    def build_pyramid(self, min_px: int = config.PYRAMID_MIN_PX) -> None:
        """Halve the image until the longest side drops below min_px"""
        level = self.base
        while max(level.width(), level.height()) > min_px and level.width() > 2 and level.height() > 2:
            level = level.scaled(
                QSize(max(1, level.width() // 2), max(1, level.height() // 2)),
                Qt.AspectRatioMode.IgnoreAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            self.levels.append(level)

    def pick_level(self, scale: float) -> Tuple[QImage, int]:
        """Pyramid level to draw from, plus its multiplier (2**level)"""
        level = 0
        if scale < 0.5 and scale > 0:
            level = int(math.ceil(math.log2(0.5 / scale)))
        level = max(0, min(level, len(self.levels) - 1))
        return self.levels[level], (1 << level)

    def snapshot(self) -> List[dict]:
        return [a.to_dict() for a in self.annotations]


# --- background loading ---------------------------------------------------

class ImageLoader(QThread):
    """Decodes the image and builds the pyramid off the UI thread (10k+ files take seconds)"""

    loaded = Signal(object)   # Document
    failed = Signal(str)

    def __init__(self, source: Path, parent=None):
        super().__init__(parent)
        self.source = Path(source)

    def run(self) -> None:  # noqa: D102 - QThread contract
        try:
            if not self.source.exists():
                raise FileNotFoundError(f"Nie ma pliku: {self.source}")
            entry = storage.entry_for_file(self.source)
            # Prefer the clean copy: with it the notes stay real objects even
            # when the original image was deleted long ago
            base_file = storage.find_base(entry.key)
            flat = False
            if base_file is not None:
                img = _read_image(base_file)
            elif entry.source is not None and entry.source.exists():
                img = _read_image(entry.source)
            else:
                img = _read_image(self.source)
                flat = True            # notes are pixels here, not objects
            annotations = [Annotation.from_dict(d) for d in storage.read_annotations(entry.sidecar)]
            doc = Document(entry.source or self.source, img, annotations, entry=entry, flat=flat)
            doc.build_pyramid()
            # Thumbnail right away, so the image shows up under "recent" even without edits
            storage.write_thumbnail(img, doc.thumb)
            self.loaded.emit(doc)
        except Exception as exc:  # pragma: no cover - error path
            self.failed.emit(str(exc))


# --- autosave -------------------------------------------------------------

@dataclass
class SaveJob:
    key: str
    base: QImage
    annotations: List[dict]
    work: Path
    sidecar: Path
    thumb: Path
    source: str
    base_file: Optional[Path] = None    # where the clean copy lives (or should live)
    flat: bool = False                  # the base already has notes burned in
    title: str = ""


class Saver(QObject):
    """Writer thread: bakes annotations into the image, coalescing queued saves"""

    saved = Signal(str, bool, str)   # key, ok, message

    def __init__(self, parent=None):
        super().__init__(parent)
        self._cond = threading.Condition()
        self._jobs: Dict[str, SaveJob] = {}
        self._busy = False
        self._closing = False
        self._buffer: Optional[QImage] = None
        self._base_jobs: List[SaveJob] = []
        self._thread = threading.Thread(target=self._loop, name="imagenotes-saver", daemon=True)
        self._thread.start()
        # The clean copy is written in its own thread: closing the app waits for the
        # visible image, not for a second full-size encode
        self._base_thread = threading.Thread(target=self._base_loop, name="imagenotes-base", daemon=True)
        self._base_thread.start()

    # --- API -------------------------------------------------------------
    def submit(self, job: SaveJob) -> None:
        with self._cond:
            self._jobs[job.key] = job
            self._cond.notify_all()

    def has_pending(self) -> bool:
        with self._cond:
            return bool(self._jobs) or self._busy

    def flush(self, timeout: float = 20.0) -> bool:
        """Wait until the save queue is empty (used on close and when switching image)"""
        deadline = time.monotonic() + timeout
        with self._cond:
            while (self._jobs or self._busy) and time.monotonic() < deadline:
                self._cond.wait(0.05)
            return not self._jobs and not self._busy

    def shutdown(self, timeout: float = 20.0) -> None:
        self.flush(timeout)
        with self._cond:
            self._closing = True
            self._cond.notify_all()
        self._thread.join(timeout=2.0)

    # --- internals -------------------------------------------------------
    def _loop(self) -> None:
        while True:
            with self._cond:
                while not self._jobs and not self._closing:
                    self._cond.wait(0.2)
                if self._closing and not self._jobs:
                    return
                jobs = list(self._jobs.values())
                self._jobs.clear()
                self._busy = True
            try:
                for job in jobs:
                    self._process(job)
            finally:
                with self._cond:
                    self._busy = False
                    self._cond.notify_all()

    def _base_loop(self) -> None:
        while True:
            with self._cond:
                while not self._base_jobs and not self._closing:
                    self._cond.wait(0.2)
                if self._closing and not self._base_jobs:
                    return
                job = self._base_jobs.pop(0)
            try:
                self._keep_base(job)
            except Exception:
                pass

    def _process(self, job: SaveJob) -> None:
        try:
            buffer = self._buffer
            if buffer is None or buffer.size() != job.base.size():
                buffer = QImage(job.base.size(), QImage.Format.Format_ARGB32)
                self._buffer = buffer
            painter = QPainter(buffer)
            if config.SAVE_FORMAT.upper() == "JPEG" and job.base.hasAlphaChannel():
                # JPEG has no alpha channel, so composite transparency onto white
                buffer.fill(QColor(255, 255, 255))
                painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
                painter.drawImage(0, 0, job.base)
            else:
                painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
                painter.drawImage(0, 0, job.base)
            painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
            render_annotations(painter, [Annotation.from_dict(d) for d in job.annotations])
            painter.end()

            job.work.parent.mkdir(parents=True, exist_ok=True)
            tmp = job.work.with_name(job.work.name + ".tmp")
            if not _write_image(buffer, tmp):
                raise RuntimeError("zapis obrazu nie powiódł się")
            os.replace(tmp, job.work)          # atomic swap, no half-written files

            storage.write_thumbnail(buffer, job.thumb)
            storage.write_sidecar(job.sidecar, Path(job.source) if job.source else None,
                                  job.annotations, job.key, title=job.title, baked=job.flat)
            self.saved.emit(job.key, True, str(job.work))
            if storage.find_base(job.key) is None and not job.flat and job.base_file is not None:
                # Queued, not written here: the clean copy is a second full encode
                with self._cond:
                    self._base_jobs.append(job)
                    self._cond.notify_all()
        except Exception as exc:
            self.saved.emit(job.key, False, str(exc))

    @staticmethod
    def _keep_base(job: SaveJob) -> None:
        if job.flat or job.base_file is None:
            return
        if storage.find_base(job.key) is not None:
            return
        tmp = job.base_file.with_name(job.base_file.name + ".part")
        try:
            job.base_file.parent.mkdir(parents=True, exist_ok=True)
            if not _write_image(job.base, tmp):
                return
            os.replace(tmp, job.base_file)   # a half-written base must never be picked up
        except Exception:
            pass      # a missing base only means the notes stay baked in
        finally:
            try:
                if tmp.exists():
                    tmp.unlink()
            except OSError:
                pass


def make_job(doc: Document) -> SaveJob:
    return SaveJob(
        key=doc.key,
        base=doc.base,
        annotations=doc.snapshot(),
        work=doc.work,
        sidecar=doc.sidecar,
        thumb=doc.thumb,
        source=str(doc.source) if doc.source else "",
        base_file=doc.entry.base,
        flat=doc.flat,
        title=doc.entry.title,
    )
