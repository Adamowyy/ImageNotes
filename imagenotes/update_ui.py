"""Update UI: background check, download with progress and the offer dialog"""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import QThread, Qt, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QMessageBox, QProgressDialog, QWidget
from PySide6.QtCore import QUrl

from . import config, updater

DIALOG_QSS = """
QMessageBox, QProgressDialog { background: #17181d; }
QMessageBox QLabel, QProgressDialog QLabel { color: #e8e9ed; font-size: 13px; }
QPushButton { color: #e8e9ed; background: #262932; border: 1px solid rgba(255,255,255,40);
    border-radius: 8px; padding: 6px 16px; min-width: 84px; }
QPushButton:hover { background: #333744; }
QPushButton:default { background: #ffd400; color: #16171b; border: 1px solid #ffe066; font-weight: 700; }
QPushButton:default:hover { background: #ffe066; }
QProgressBar { background: #22242b; border: 1px solid rgba(255,255,255,32); border-radius: 6px;
    height: 14px; text-align: center; color: #e8e9ed; }
QProgressBar::chunk { background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
    stop:0 #ffd400, stop:1 #ff9f00); border-radius: 5px; }
"""


class CheckThread(QThread):
    """Asks GitHub for the newest release off the UI thread"""

    found = Signal(object)      # release dict
    none = Signal(str)          # reason ("" when simply up to date)

    def run(self) -> None:  # noqa: D102 - QThread contract
        try:
            release = updater.fetch_latest_release()
        except Exception as exc:
            self.none.emit(str(exc))
            return
        if not release:
            self.none.emit("Wydanie nie zawiera pliku ImageNotes.exe.")
            return
        if not updater.is_newer(release.get("version")):
            self.none.emit("")
            return
        self.found.emit(release)


class DownloadThread(QThread):
    """Downloads the release asset and verifies it"""

    progress = Signal(int, int)     # done, total
    ready = Signal(str)             # local path
    failed = Signal(str)

    def __init__(self, release: dict, parent=None):
        super().__init__(parent)
        self.release = release

    def run(self) -> None:  # noqa: D102 - QThread contract
        try:
            path = updater.download_update(self.release, progress=self._report)
        except Exception as exc:
            self.failed.emit(str(exc))
            return
        self.ready.emit(str(path))

    def _report(self, done: int, total: int) -> None:
        self.progress.emit(done, total)


def _style(message_box: QMessageBox) -> QMessageBox:
    message_box.setStyleSheet(DIALOG_QSS)
    return message_box


def offer_update(parent: Optional[QWidget], release: dict) -> str:
    """Ask about a newer release: 'install', 'later' or 'skip'"""
    box = _style(QMessageBox(parent))
    box.setWindowTitle("Aktualizacja ImageNotes")
    box.setIcon(QMessageBox.Icon.Information)
    notes = (release.get("notes") or "").strip()
    if len(notes) > 600:
        notes = notes[:600].rstrip() + "\u2026"
    body = (f"Dostępna jest nowa wersja <b>{release['version']}</b> "
            f"(masz {config.VERSION}).")
    if notes:
        body += f"<br><br><span style='color:#b9bfca'>{notes}</span>"
    box.setText(body)
    install = box.addButton("Zainstaluj", QMessageBox.ButtonRole.AcceptRole)
    later = box.addButton("P\u00f3\u017aniej", QMessageBox.ButtonRole.RejectRole)
    skip = box.addButton("Pomi\u0144 t\u0119 wersj\u0119", QMessageBox.ButtonRole.DestructiveRole)
    box.setDefaultButton(install)
    box.exec()
    clicked = box.clickedButton()
    if clicked is install:
        return "install"
    if clicked is skip:
        return "skip"
    return "later"


def download_with_progress(parent: Optional[QWidget], release: dict,
                           on_done, on_failed) -> QThread:
    """Show a progress dialog and hand the downloaded path (or an error) back"""
    dialog = QProgressDialog("Pobieram ImageNotes\u2026", "Anuluj", 0, 0, parent)
    dialog.setWindowTitle("Aktualizacja")
    dialog.setWindowModality(Qt.WindowModality.WindowModal)
    dialog.setMinimumDuration(0)
    dialog.setAutoClose(False)
    dialog.setAutoReset(False)
    dialog.setStyleSheet(DIALOG_QSS)
    dialog.setMinimumWidth(420)

    thread = DownloadThread(release, parent)
    state = {"error": ""}

    def on_progress(done: int, total: int) -> None:
        if total > 0:
            dialog.setMaximum(total)
            dialog.setValue(done)
            dialog.setLabelText(
                f"Pobieram ImageNotes {release['version']}\u2026 "
                f"{done / 1048576:.1f} z {total / 1048576:.1f} MB"
            )
        else:
            dialog.setLabelText(f"Pobieram ImageNotes {release['version']}\u2026 {done // 1024} KB")

    def on_ready(path: str) -> None:
        dialog.reset()
        dialog.close()
        on_done(path)

    def on_error(message: str) -> None:
        state["error"] = message
        dialog.reset()
        dialog.close()
        on_failed(message)

    thread.progress.connect(on_progress)
    thread.ready.connect(on_ready)
    thread.failed.connect(on_error)
    dialog.canceled.connect(lambda: _cancel(thread, dialog))
    thread.start()
    dialog.show()
    return thread


def _cancel(thread: QThread, dialog: QProgressDialog) -> None:
    thread.requestInterruption()
    dialog.reset()
    dialog.close()


def open_release_page(release: Optional[dict] = None) -> None:
    url = (release or {}).get("page") or f"{config.PROJECT_URL}/releases/latest"
    QDesktopServices.openUrl(QUrl(url))


def installed_message(parent: Optional[QWidget], release: dict) -> None:
    """Source runs cannot swap an exe, so point at the release page instead"""
    box = _style(QMessageBox(parent))
    box.setWindowTitle("Aktualizacja")
    box.setIcon(QMessageBox.Icon.Information)
    box.setText(
        f"Dostępna jest wersja <b>{release['version']}</b>, a uruchomiona jest "
        f"{config.VERSION} ze źródeł.<br><br>"
        "Automatyczna podmiana działa tylko w wersji ImageNotes.exe. "
        "Pobierz nowe wydanie z GitHuba albo zaktualizuj repozytorium."
    )
    open_button = box.addButton("Otwórz wydanie", QMessageBox.ButtonRole.AcceptRole)
    box.addButton("Zamknij", QMessageBox.ButtonRole.RejectRole)
    box.setDefaultButton(open_button)
    box.exec()
    if box.clickedButton() is open_button:
        open_release_page(release)
