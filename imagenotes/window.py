"""Main window: canvas, floating overlays, autosave, drag and drop, shortcuts"""

from __future__ import annotations

import os
import shutil
import time
from pathlib import Path
from typing import Optional

from PySide6.QtCore import QPoint, QTimer, Qt, QUrl
from PySide6.QtGui import QDesktopServices, QKeySequence, QShortcut
from PySide6.QtWidgets import QFileDialog, QInputDialog, QMainWindow, QMessageBox, QProgressDialog

from . import config, document, storage, update_ui, updater
from .canvas import TOOL_ARROW, TOOL_CHECK, TOOL_CROSS, TOOL_SELECT, TOOL_STROKE, TOOL_TEXT, CanvasWidget
from .document import ImageLoader
from .overlay import RecentBubble, RecentPopup, ToolPanel

UPDATE_CHECK_INTERVAL_S = 12 * 3600


class MainWindow(QMainWindow):
    """Minimal window: just the image and two floating overlays"""

    def __init__(self, settings: dict, initial_path: Optional[Path] = None, parent=None):
        super().__init__(parent)
        self.settings = settings
        self.setWindowTitle(config.APP_NAME)
        self.setMinimumSize(700, 460)
        self.setAcceptDrops(True)

        size = settings.get("window") or config.DEFAULTS["window"]
        try:
            self.resize(int(size[0]), int(size[1]))
        except Exception:
            self.resize(1500, 950)

        self.canvas = CanvasWidget(self)
        self.setCentralWidget(self.canvas)

        self.panel = ToolPanel(self.canvas)
        self.bubble = RecentBubble(self.canvas)
        self.popup = RecentPopup(self)

        self.saver = document.Saver(self)
        self.saver.saved.connect(self._on_saved)
        self._loader: Optional[ImageLoader] = None
        self._check_thread: Optional[update_ui.CheckThread] = None
        self._download_thread = None
        self._pending_release: Optional[dict] = None
        self._pending_view: Optional[dict] = None
        self._pending_relink = False
        self._export_thread = None
        self._closing = False
        self._closed_done = False
        self._save_dialog: Optional[QProgressDialog] = None

        self._autosave = QTimer(self)
        self._autosave.setSingleShot(True)
        self._autosave.setInterval(config.AUTOSAVE_DELAY_MS)
        self._autosave.timeout.connect(self._save_now)

        self._wire()
        self._build_shortcuts()
        self._refresh_bubble()
        self._reposition_overlays()

        if initial_path is not None:
            self.open_image(initial_path)
        else:
            QTimer.singleShot(0, self._restore_session)

        QTimer.singleShot(1200, self._after_start)

    # --- signal wiring ---------------------------------------------------
    def _wire(self) -> None:
        self.canvas.edited.connect(self._on_edited)
        self.canvas.selectionChanged.connect(self._sync_selection)
        self.canvas.zoomChanged.connect(lambda _=0.0: self._update_title())
        self.canvas.documentChanged.connect(self._update_title)
        self.canvas.resized.connect(self._reposition_overlays)
        self.canvas.toolRequested.connect(self.panel.set_tool)

        self.panel.toolChanged.connect(self.canvas.set_tool)
        self.panel.colorChanged.connect(self.canvas.set_color)
        self.panel.widthChanged.connect(self.canvas.set_width)
        self.panel.sizeChanged.connect(self.canvas.set_size)
        self.panel.angleChanged.connect(self.canvas.set_angle)
        self.panel.gestureStarted.connect(self.canvas.begin_gesture)
        self.panel.gestureEnded.connect(self.canvas.end_gesture)
        self.panel.undoRequested.connect(self._undo)
        self.panel.redoRequested.connect(self._redo)
        self.panel.deleteRequested.connect(self.canvas.delete_selection)
        self.panel.saveRequested.connect(lambda: self._save_now(force=True))
        self.panel.exportRequested.connect(self.export_baked)
        self.panel.fitRequested.connect(self.canvas.fit)
        self.panel.updateRequested.connect(lambda: self.check_updates(manual=True))
        self.panel.pickRequested.connect(self.choose_file)
        self.panel.recentRequested.connect(self._show_recent_popup)
        self.panel.folderRequested.connect(self.open_workspace_folder)
        self.panel.relinkRequested.connect(self.relink_base)

        self.bubble.clickedBubble.connect(self._show_recent_popup)
        self.popup.openRequested.connect(self.open_image)
        self.popup.pickRequested.connect(self.choose_file)
        self.popup.folderRequested.connect(self.open_workspace_folder)
        self.popup.renameRequested.connect(self.rename_entry)
        self.popup.duplicateRequested.connect(self.duplicate_entry)
        self.popup.deleteRequested.connect(self.delete_entry)
        self.popup.revealRequested.connect(self.reveal_entry)

    def _build_shortcuts(self) -> None:
        def sc(sequence: str, slot) -> None:
            shortcut = QShortcut(QKeySequence(sequence), self)
            shortcut.activated.connect(slot)

        sc("Ctrl+O", self.choose_file)
        sc("Ctrl+S", lambda: self._save_now(force=True))
        sc("Ctrl+E", self.export_baked)
        sc("Ctrl+Z", self._undo)
        sc("Ctrl+Shift+Z", self._redo)
        sc("Ctrl+Y", self._redo)
        sc("Ctrl+0", self.canvas.fit)
        sc("Ctrl++", self.canvas.zoom_in)
        sc("Ctrl+=", self.canvas.zoom_in)
        sc("Ctrl+-", self.canvas.zoom_out)
        sc("F11", self._toggle_fullscreen)
        sc("F2", self.rename_current)

    # --- editing / saving ------------------------------------------------
    def _on_edited(self) -> None:
        self.panel.set_state("dirty")
        self._autosave.start()
        self._sync_selection()
        self._update_title()

    def _undo(self) -> None:
        if self.canvas.editing:
            return
        self.canvas.undo()

    def _redo(self) -> None:
        if self.canvas.editing:
            return
        self.canvas.redo()

    def _save_now(self, force: bool = False) -> None:
        """Writes the working file; nothing changed means nothing to write, unless forced"""
        doc = self.canvas.document
        if doc is None:
            return
        if not doc.dirty and not force:
            return
        self._autosave.stop()
        self.saver.submit(document.make_job(doc))
        self.panel.set_state("saving")

    def _on_saved(self, key: str, ok: bool, message: str) -> None:
        doc = self.canvas.document
        if doc is not None and doc.key == key:
            if ok:
                doc.dirty = False
                doc.saved_at = time.time()
            self.panel.set_state("saved" if ok else "error", message)
            if ok and doc.flat:
                self._show_baked_notice(doc)
            self._update_title()
        if ok:
            self._refresh_bubble(reffresh=True)
        else:
            print(f"[ImageNotes] błąd zapisu ({key}): {message}")
        if self._closing and not self.saver.has_pending():
            self._finish_close()

    # --- opening images --------------------------------------------------
    def _remember_session(self) -> None:
        """Store the image on screen plus its zoom and centre for the next launch"""
        doc = self.canvas.document
        if doc is None:
            return
        state = self.canvas.view_state()
        self.settings["session"] = {
            "key": doc.key,
            "scale": round(float(state["scale"]), 6),
            "x": round(float(state["x"]), 1),
            "y": round(float(state["y"]), 1),
        }

    def _restore_session(self) -> None:
        """Reopen the image that was open when the app was closed last time"""
        if self.canvas.document is not None:
            return
        session = self.settings.get("session") or {}
        key = str(session.get("key") or "")
        entry = storage.entry_for_key(key) if key else storage.last_entry()
        if entry is None or not entry.open_target.exists():
            return
        self._pending_view = session if key and key == entry.key else None
        self.open_image(entry.open_target)

    def open_image(self, path) -> None:
        path = Path(str(path))
        if not path.exists():
            self._warn(f"Nie ma takiego pliku:\n{path}")
            return
        if path.suffix.lower() not in config.IMAGE_SUFFIXES:
            self._warn(f"Nieobsługiwany format pliku:\n{path.name}")
            return
        entry = storage.entry_for_file(path)
        current = self.canvas.document
        if current is not None and current.key == entry.key:
            self._raise()
            return

        self._remember_session()
        self._save_now()  # close the previous image (the write happens in the background)
        self.canvas.set_message(f"Wczytuję {path.name}…")
        self.panel.set_state("idle", str(path))
        self._loader = ImageLoader(path, self)
        self._loader.loaded.connect(self._on_loaded)
        self._loader.failed.connect(self._on_load_failed)
        self._loader.start()
        self._raise()

    def _on_loaded(self, doc) -> None:
        self.canvas.set_document(doc)
        self.panel.set_state("idle", str(doc.work))
        if doc.flat:
            self._show_baked_notice(doc)
        else:
            self.panel.set_notice("")
            self.panel.set_relink(None)
        self._refresh_bubble()
        self._reposition_overlays()
        self._update_title()
        self._raise()
        view, self._pending_view = self._pending_view, None
        if view and str(view.get("key") or "") == doc.key:
            self.canvas.set_view(view.get("scale", 0), view.get("x", 0), view.get("y", 0))
            self._update_title()
        if self._pending_relink:
            self._pending_relink = False
            doc.dirty = True          # rewrite the working copy from the clean original
            self._autosave.start()

    def _show_baked_notice(self, doc) -> None:
        """An old working copy has its notes baked into pixels; offer the original"""
        self.panel.set_notice(
            f"{len(doc.legacy)} starych notatek jest częścią obrazu. "
            "Nowe rysujesz normalnie; żeby ruszać stare, wskaż oryginał."
        )
        self.panel.set_relink("Wskaż oryginał…")

    def _on_load_failed(self, message: str) -> None:
        if self.canvas.document is None:
            self.canvas.set_message(
                "Nie udało się otworzyć zdjęcia.\n"
                "Przeciągnij plik tutaj lub wybierz z listy w lewym górnym rogu."
            )
        else:
            self.canvas.set_message("")
        self._warn(message)

    def choose_file(self) -> None:
        last_dir = self.settings.get("last_dir") or str(Path.home() / "Desktop")
        pattern = " ".join(f"*{s}" for s in sorted(config.IMAGE_SUFFIXES))
        path, _ = QFileDialog.getOpenFileName(
            self, "Wybierz zdjęcie", last_dir, f"Zdjęcia ({pattern});;Wszystkie pliki (*)"
        )
        if path:
            self.settings["last_dir"] = str(Path(path).parent)
            config.save_settings(self.settings)
            self.open_image(path)

    def open_workspace_folder(self) -> None:
        config.ensure_dirs()
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(config.WORKSPACE_DIR)))

    # --- project management ----------------------------------------------
    def _refresh_popup(self) -> None:
        """Rebuild the open list so a rename or a delete shows up immediately"""
        if self.popup.isVisible():
            self.popup.set_entries(storage.recent_entries(8))
            self.popup.adjustSize()

    def rename_entry(self, entry: storage.RecentEntry) -> None:
        title, ok = QInputDialog.getText(
            self, "Zmień nazwę", f"Nazwa dla „{entry.display_name}”:",
            text=entry.stem,
        )
        if not ok:
            return
        title = title.strip()
        if not title:
            return
        if not storage.rename_entry(entry, title):
            self._warn("Nie udało się zmienić nazwy — brak pliku notatek.")
            return
        doc = self.canvas.document
        if doc is not None and doc.key == entry.key:
            doc.entry.title = title
            self._update_title()
        self._refresh_popup()
        self._refresh_bubble()

    def rename_current(self) -> None:
        doc = self.canvas.document
        if doc is None:
            return
        self.rename_entry(doc.entry)

    def duplicate_entry(self, entry: storage.RecentEntry) -> None:
        doc = self.canvas.document
        if doc is not None and doc.key == entry.key:
            self._save_now(force=True)      # clone the notes as they are on screen now
        self.saver.flush(10.0)
        copy = storage.duplicate_entry(entry)
        if copy is None:
            self._warn("Nie udało się zduplikować zdjęcia.")
            return
        self._refresh_popup()
        self.panel.set_state("saved", f"Kopia: {copy.display_name}")

    def delete_entry(self, entry: storage.RecentEntry) -> None:
        answer = QMessageBox.question(
            self,
            "Usunąć zdjęcie?",
            f"Usunąć „{entry.display_name}” wraz z notatkami?\n\n"
            f"Plik roboczy: {entry.work.name}\n"
            "Oryginalne zdjęcie nie jest ruszane.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        doc = self.canvas.document
        if doc is not None and doc.key == entry.key:
            self.canvas.set_document(None)     # stop touching files that are about to vanish
            self.panel.set_notice("")
            self.panel.set_relink(None)
            self.panel.set_state("idle")
        self.saver.flush(5.0)
        storage.delete_entry(entry)
        self._refresh_popup()
        self._refresh_bubble()

    def reveal_entry(self, entry: storage.RecentEntry) -> None:
        folder = entry.folder if entry.source and entry.source.exists() else config.WORKSPACE_DIR
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))

    def relink_base(self) -> None:
        """Point a baked project at a clean original so the notes become objects again"""
        doc = self.canvas.document
        if doc is None:
            return
        start = self.settings.get("last_dir") or str(Path.home() / "Desktop")
        pattern = " ".join(f"*{s}" for s in sorted(config.IMAGE_SUFFIXES))
        path, _ = QFileDialog.getOpenFileName(
            self, "Wskaż oryginalne zdjęcie (bez notatek)", start,
            f"Zdjęcia ({pattern});;Wszystkie pliki (*)",
        )
        if path:
            self.relink_to(Path(path))

    def relink_to(self, source: Path) -> None:
        """Keep a private clean copy of `source` and reload the project on top of it"""
        doc = self.canvas.document
        if doc is None or not source.exists():
            return
        target = storage.base_path(doc.key, source.suffix)
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)
        except OSError as exc:
            self._warn(f"Nie udało się zapisać kopii oryginału:\n{exc}")
            return
        self._pending_relink = True
        self._reload_document(source)

    def _reload_document(self, base_source: Path) -> None:
        doc = self.canvas.document
        if doc is None:
            return
        self._save_now(force=True)
        self.saver.flush(20.0)
        self.settings["last_dir"] = str(base_source.parent)
        config.save_settings(self.settings)
        self.canvas.set_message("Wczytuję oryginał…")
        self._loader = ImageLoader(doc.work, self)
        self._loader.loaded.connect(self._on_loaded)
        self._loader.failed.connect(self._on_load_failed)
        self._loader.start()

    # --- export ------------------------------------------------------------
    def export_baked(self) -> None:
        """Save a separate copy with the notes burned in; the working file stays clean"""
        doc = self.canvas.document
        if doc is None:
            return
        start = self.settings.get("last_dir") or str(Path.home() / "Desktop")
        pattern = " ".join(f"*{s}" for s in sorted(config.IMAGE_SUFFIXES))
        path, _ = QFileDialog.getSaveFileName(
            self, "Zapisz kopię z notatkami",
            str(Path(start) / f"{doc.entry.stem}-z-notatkami{config.SAVE_SUFFIX}"),
            f"Zdjęcia ({pattern});;Wszystkie pliki (*)",
        )
        if not path:
            return
        target = Path(path)
        if target.suffix.lower() not in config.IMAGE_SUFFIXES:
            target = target.with_suffix(config.SAVE_SUFFIX)
        self.settings["last_dir"] = str(target.parent)
        config.save_settings(self.settings)
        self.panel.set_state("saving", "Zapisuję kopię z notatkami…")
        self._export_thread = document.BakedExport(doc.base, doc.export_snapshot(), target, self)
        self._export_thread.done.connect(self._on_exported)
        self._export_thread.start()

    def _on_exported(self, path: str, ok: bool, message: str) -> None:
        self._export_thread = None
        if ok:
            self.panel.set_state("saved", f"Kopia: {Path(path).name}")
        else:
            self.panel.set_state("error", message)
            self._warn(f"Nie udało się zapisać kopii:\n{message}")

    # --- updates ---------------------------------------------------------
    def _after_start(self) -> None:
        failed = updater.failed_version()
        if failed:
            updater.clear_failed()
            QMessageBox.information(
                self, config.APP_NAME,
                f"Aktualizacja do wersji {failed} nie wystartowała, więc wróciłem do "
                f"wersji {config.VERSION}. Spróbuj ponownie później.",
            )
        last = float(self.settings.get("update_checked_at") or 0)
        if time.time() - last >= UPDATE_CHECK_INTERVAL_S:
            self.check_updates(manual=False)

    def check_updates(self, manual: bool = False) -> None:
        if self._check_thread is not None and self._check_thread.isRunning():
            return
        self._check_thread = update_ui.CheckThread(self)
        self._check_thread.found.connect(lambda release, m=manual: self._on_update_found(release, m))
        self._check_thread.none.connect(lambda reason, m=manual: self._on_update_none(reason, m))
        self._check_thread.start()

    def _on_update_found(self, release: dict, manual: bool) -> None:
        self.settings["update_checked_at"] = time.time()
        config.save_settings(self.settings)
        self.panel.set_update(release["version"])
        if not manual and self.settings.get("update_skipped") == release["version"]:
            return
        choice = update_ui.offer_update(self, release)
        if choice == "install":
            self._install_update(release)
        elif choice == "skip":
            self.settings["update_skipped"] = release["version"]
            config.save_settings(self.settings)

    def _on_update_none(self, reason: str, manual: bool) -> None:
        # A failed check must not count as "checked", or a dropped connection would
        # silence the updater for the next 12 hours
        if not reason:
            self.settings["update_checked_at"] = time.time()
            config.save_settings(self.settings)
        if not manual:
            return
        if reason:
            self._warn(f"Nie udało się sprawdzić aktualizacji.\n\n{reason}")
        else:
            QMessageBox.information(
                self, config.APP_NAME,
                f"Masz najnowszą wersję ({config.VERSION}).",
            )

    def _install_update(self, release: dict) -> None:
        self._pending_release = release
        if not updater.can_self_update():
            update_ui.installed_message(self, release)
            return
        self._download_thread = update_ui.download_with_progress(
            self, release, self._on_update_downloaded, self._on_update_failed
        )

    def _on_update_downloaded(self, path: str) -> None:
        release = self._pending_release or {}
        try:
            updater.launch_self_update(Path(path), str(release.get("version") or ""))
        except Exception as exc:
            self._warn(f"Nie udało się podmienić pliku programu.\n\n{exc}")
            update_ui.open_release_page(release)
            return
        self._save_now(force=True)
        if self.saver.has_pending():
            self.saver.flush(20.0)
        self.close()

    def _on_update_failed(self, message: str) -> None:
        self._warn(f"Nie udało się pobrać aktualizacji.\n\n{message}")

    # --- overlays --------------------------------------------------------
    def _reposition_overlays(self) -> None:
        margin = 12
        self.panel.adjustSize()
        self.panel.move(
            max(margin, self.canvas.width() - self.panel.width() - margin),
            margin,
        )
        self.bubble.move(margin, margin)
        self.panel.raise_()
        self.bubble.raise_()

    def _show_recent_popup(self) -> None:
        self.popup.set_entries(storage.recent_entries(8))
        self.popup.adjustSize()
        pos = self.bubble.mapToGlobal(QPoint(0, self.bubble.height() + 6))
        screen = self.screen().availableGeometry() if self.screen() else None
        if screen is not None:
            pos.setX(min(max(pos.x(), screen.left() + 4), screen.right() - self.popup.width() - 4))
            pos.setY(min(pos.y(), screen.bottom() - self.popup.height() - 4))
        self.popup.move(pos)
        self.popup.show()

    def _refresh_bubble(self, reffresh: bool = False) -> None:
        doc = self.canvas.document
        entry = None
        if doc is not None:
            entry = storage.entry_for_key(doc.key) or doc.entry
        else:
            entry = storage.last_entry()
        pixmap = storage.thumb_pixmap(entry, reffresh=reffresh) if entry is not None else None
        self.bubble.set_thumbnail(pixmap)

    def _sync_selection(self) -> None:
        sel = self.canvas.selection
        self.panel.set_has_selection(sel is not None)
        self.panel.set_can_undo(self.canvas.can_undo, self.canvas.can_redo)
        if sel is not None:
            self.panel.set_values(width=sel.width, size=sel.size, angle=sel.angle, color=sel.color)

    def _update_title(self) -> None:
        doc = self.canvas.document
        if doc is None:
            self.setWindowTitle(f"{config.APP_NAME} — bez zdjęcia • {config.AUTHOR_CREDIT}")
            return
        zoom = self.canvas.scale * 100.0
        zoom_text = f"{zoom:.0f}%" if zoom >= 10 else f"{zoom:.1f}%"
        dirty = " •" if doc.dirty else ""
        notes = f"notatki: {len(doc.annotations)}"
        if doc.legacy:
            notes += f" (+{len(doc.legacy)} wypalone)"
        self.setWindowTitle(
            f"{config.APP_NAME} — {doc.title} • {doc.width}×{doc.height} • "
            f"{zoom_text} • {notes}{dirty} • {config.AUTHOR_CREDIT}"
        )

    # --- drag & drop, closing --------------------------------------------
    def dragEnterEvent(self, event) -> None:  # noqa: D102
        if self._dropped_image(event) is not None:
            event.acceptProposedAction()

    def dragMoveEvent(self, event) -> None:  # noqa: D102
        if self._dropped_image(event) is not None:
            event.acceptProposedAction()

    def dropEvent(self, event) -> None:  # noqa: D102
        path = self._dropped_image(event)
        if path is not None:
            event.acceptProposedAction()
            self.open_image(path)

    def _dropped_image(self, event) -> Optional[Path]:
        try:
            mime = event.mimeData()
            if not mime.hasUrls():
                return None
            for url in mime.urls():
                local = url.toLocalFile()
                if local and Path(local).suffix.lower() in config.IMAGE_SUFFIXES:
                    return Path(local)
        except Exception:
            return None
        return None

    def _toggle_fullscreen(self) -> None:
        if self.isFullScreen():
            self.showNormal()
        else:
            self.showFullScreen()

    def _needs_save(self) -> bool:
        doc = self.canvas.document
        return (doc is not None and doc.dirty) or self.saver.has_pending()

    def closeEvent(self, event) -> None:  # noqa: D102
        if self._closing and not self._closed_done:
            event.ignore()      # already saving; a second X must not stack dialogs
            return
        if self._closed_done or not self._needs_save():
            self._close_window(event)
            return
        # Closing must not freeze the window: the save runs in its own thread and the
        # app goes away when the write is done. A plain wait here showed up as
        # "Not responding" on large maps.
        event.ignore()
        self._closing = True
        self.popup.hide()
        self._remember_session()
        self.settings["window"] = [self.width(), self.height()]
        config.save_settings(self.settings)
        self._save_dialog = QProgressDialog("Zapisuję zmiany\u2026", "", 0, 0, self)
        self._save_dialog.setCancelButton(None)
        self._save_dialog.setWindowTitle(config.APP_NAME)
        self._save_dialog.setWindowModality(Qt.WindowModality.WindowModal)
        self._save_dialog.setMinimumWidth(340)
        self._save_dialog.setStyleSheet(update_ui.DIALOG_QSS)
        self._save_dialog.show()
        self._save_now()
        QTimer.singleShot(180000, self._finish_close)   # escape hatch

    def _close_window(self, event) -> None:
        self.popup.hide()
        self._remember_session()
        self.settings["window"] = [self.width(), self.height()]
        config.save_settings(self.settings)
        self.saver.shutdown(timeout=3.0)
        super().closeEvent(event)

    def _finish_close(self) -> None:
        """The queue is empty (or we waited long enough): close for real"""
        if self._closed_done:
            return
        self._closed_done = True
        if self._save_dialog is not None:
            self._save_dialog.close()
            self._save_dialog = None
        self.close()

    # --- helpers ---------------------------------------------------------
    def _raise(self) -> None:
        if self.isMinimized():
            self.showNormal()
        self.raise_()
        self.activateWindow()

    def _warn(self, message: str) -> None:
        QMessageBox.warning(self, config.APP_NAME, message)
