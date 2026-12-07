"""Floating tool panel and recent-images bubble, children of the canvas"""

from __future__ import annotations

from typing import List, Optional

from PySide6.QtCore import QPoint, QSize, Qt, Signal
from PySide6.QtGui import QAction, QColor, QIcon, QPixmap
from PySide6.QtWidgets import (
    QButtonGroup,
    QColorDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMenu,
    QMessageBox,
    QSizePolicy,
    QSlider,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from . import config, icons, storage
from .canvas import (
    TOOL_ARROW,
    TOOL_CHECK,
    TOOL_CROSS,
    TOOL_ERASE,
    TOOL_SELECT,
    TOOL_STROKE,
    TOOL_TEXT,
)

PANEL_QSS = """
#panel {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                stop:0 rgba(28,30,36,242), stop:1 rgba(17,18,22,244));
    border: 1px solid rgba(255,255,255,30);
    border-radius: 16px;
}
#panel QLabel { color: #dfe2e8; font-size: 12px; }
#panel QLabel#title { color: #8e97a6; font-size: 11px; font-weight: 700; letter-spacing: 2px; }
#panel QLabel#version { color: #87909f; font-size: 10px; }
#panel QLabel#section { color: #87909f; font-size: 9px; font-weight: 700; letter-spacing: 1.6px; }
#panel QLabel#state { font-size: 15px; }
#panel QLabel#hint { color: #a6aebd; font-size: 10px; }
#panel QLabel#signature { color: #949cab; font-size: 10px; letter-spacing: 0.6px; }
#panel QFrame#line { background: rgba(255,255,255,22); max-height: 1px; border: none; }
#panel QToolButton {
    color: #eceef2; background: rgba(255,255,255,12);
    border: 1px solid rgba(255,255,255,22); border-radius: 10px;
    padding: 2px;
}
#panel QToolButton:hover { background: rgba(255,255,255,30); border-color: rgba(255,255,255,48); }
#panel QToolButton:pressed { background: rgba(255,255,255,46); }
#panel QToolButton:checked {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                stop:0 rgba(255,216,60,235), stop:1 rgba(247,190,0,235));
    border: 1px solid #ffe066;
}
#panel QToolButton:disabled { color: rgba(255,255,255,70); background: rgba(255,255,255,6);
    border-color: rgba(255,255,255,12); }
#panel QToolButton#ghost { background: transparent; border: none; }
#panel QToolButton#ghost:hover { background: rgba(255,255,255,24); }
#panel QToolButton::menu-indicator { image: none; width: 0px; }
#panel QSlider { min-height: 20px; }
#panel QSlider::groove:horizontal { height: 6px; background: rgba(255,255,255,34); border-radius: 3px; }
#panel QSlider::sub-page:horizontal { background: rgba(255,212,0,168); border-radius: 3px; }
#panel QSlider::handle:horizontal {
    width: 14px; height: 14px; margin: -5px 0; background: #ffe066;
    border: 1px solid rgba(0,0,0,90); border-radius: 7px;
}
#panel QSlider::handle:horizontal:hover { background: #fff2ab; }
#panel QToolButton#update {
    color: #1d1e22; font-weight: 700; font-size: 11px; padding: 5px 10px;
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                stop:0 rgba(255,216,60,240), stop:1 rgba(247,190,0,240));
    border: 1px solid #ffe066; border-radius: 10px;
}
#panel QToolButton#update:hover { background: #ffe066; }
"""

TOOLS = [
    (TOOL_SELECT, "select", "Zaznacz / przesuwaj notatki  (V)"),
    (TOOL_TEXT, "text", "Dodaj tekst  (T)"),
    (TOOL_ARROW, "arrow", "Strza\u0142ka  (A)"),
    (TOOL_CROSS, "cross", "Krzy\u017cyk / b\u0142\u0105d  (X)"),
    (TOOL_CHECK, "check", "Checkmark / OK  (C)"),
    (TOOL_STROKE, "pen", "Rysowanie odr\u0119czne  (B)"),
    (TOOL_ERASE, "eraser", "Gumka \u2014 przeci\u0105gnij po notatce, aby j\u0105 usun\u0105\u0107  (E)"),
]


class ToolPanel(QWidget):
    """Tool panel: mode, colour, width, size, angle and actions. Always top-right"""

    toolChanged = Signal(str)
    colorChanged = Signal(str)
    widthChanged = Signal(int)
    sizeChanged = Signal(int)
    angleChanged = Signal(int)
    gestureStarted = Signal()
    gestureEnded = Signal()
    undoRequested = Signal()
    redoRequested = Signal()
    deleteRequested = Signal()
    saveRequested = Signal()
    exportRequested = Signal()
    fitRequested = Signal()
    updateRequested = Signal()
    pickRequested = Signal()
    recentRequested = Signal()
    folderRequested = Signal()
    relinkRequested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("panel")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setStyleSheet(PANEL_QSS)
        self.setFixedWidth(320)

        self._glyphs = icons.cache()
        self._tool_buttons: dict[str, QToolButton] = {}
        self._swatches: dict[str, QToolButton] = {}
        self._current_color = config.DEFAULT_COLOR

        root = QVBoxLayout(self)
        root.setContentsMargins(12, 10, 12, 10)
        root.setSpacing(7)

        root.addLayout(self._header())
        root.addWidget(self._section("NARZ\u0118DZIA"))
        root.addWidget(self._row_tools())
        root.addWidget(self._section("KOLOR"))
        root.addWidget(self._row_colors())
        self._width_slider, self._width_label, row = self._slider_row(
            "Grubo\u015b\u0107", 1, 80, config.DEFAULT_WIDTH, self.widthChanged
        )
        root.addWidget(row)
        self._size_slider, self._size_label, row = self._slider_row(
            "Rozmiar", 8, 400, config.DEFAULT_TEXT_SIZE, self.sizeChanged
        )
        root.addWidget(row)
        self._angle_slider, self._angle_label, row = self._slider_row(
            "K\u0105t", 0, 359, config.DEFAULT_ANGLE, self.angleChanged, suffix="\u00b0"
        )
        root.addWidget(row)
        root.addWidget(self._line())
        root.addWidget(self._row_actions())
        self._update_btn = self._update_badge()
        root.addWidget(self._update_btn)
        root.addWidget(self._hint())
        root.addWidget(self._signature_label())

        self.set_tool(TOOL_SELECT)

    # --- rows -------------------------------------------------------------
    def _header(self) -> QHBoxLayout:
        header = QHBoxLayout()
        header.setSpacing(6)
        title = QLabel("NOTATKI")
        title.setObjectName("title")
        header.addWidget(title)
        version = QLabel(f"v{config.VERSION}")
        version.setObjectName("version")
        header.addWidget(version)
        header.addStretch(1)
        self._state = QLabel("\u25cf")
        self._state.setObjectName("state")
        self._state.setToolTip("Zapisane (autozapis po ka\u017cdej edycji)")
        header.addWidget(self._state)
        menu_btn = QToolButton()
        menu_btn.setObjectName("ghost")
        menu_btn.setIcon(self._glyphs["dots"])
        menu_btn.setIconSize(QSize(18, 18))
        menu_btn.setFixedSize(26, 26)
        menu_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        menu_btn.setToolTip("Wi\u0119cej")
        menu_btn.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        menu_btn.setMenu(self._main_menu())
        header.addWidget(menu_btn)
        return header

    def _main_menu(self) -> QMenu:
        menu = QMenu(self)
        entries = (
            ("Otw\u00f3rz zdj\u0119cie\u2026", "Ctrl+O", self.pickRequested),
            ("Ostatnie zdj\u0119cia\u2026", "", self.recentRequested),
            ("Poka\u017c folder projektu", "", self.folderRequested),
        )
        for text, shortcut, signal in entries:
            action = QAction(text, menu)
            if shortcut:
                action.setShortcut(shortcut)
            action.triggered.connect(signal.emit)
            menu.addAction(action)
        menu.addSeparator()
        update = QAction("Sprawd\u017a aktualizacje\u2026", menu)
        update.triggered.connect(self.updateRequested.emit)
        menu.addAction(update)
        about = QAction(f"O programie {config.APP_NAME}\u2026", menu)
        about.triggered.connect(self._show_about)
        menu.addAction(about)
        return menu

    def _section(self, text: str) -> QLabel:
        label = QLabel(text)
        label.setObjectName("section")
        return label

    def _line(self) -> QFrame:
        line = QFrame()
        line.setObjectName("line")
        line.setFrameShape(QFrame.Shape.HLine)
        line.setFixedHeight(1)
        return line

    def _row_tools(self) -> QWidget:
        """One horizontal toolbar: seven equal buttons instead of a cramped grid"""
        row = QWidget()
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        layout.addStretch(1)
        group = QButtonGroup(self)
        group.setExclusive(True)
        for tool, glyph, tip in TOOLS:
            btn = QToolButton()
            btn.setIcon(self._glyphs[glyph])
            btn.setIconSize(QSize(20, 20))
            btn.setToolTip(tip)
            btn.setCheckable(True)
            btn.setFixedSize(38, 32)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda _=False, t=tool: self.toolChanged.emit(t))
            group.addButton(btn)
            layout.addWidget(btn)
            self._tool_buttons[tool] = btn
        layout.addStretch(1)
        return row

    def _row_colors(self) -> QWidget:
        row = QWidget()
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(5)
        group = QButtonGroup(self)
        group.setExclusive(True)
        for color in config.PALETTE:
            btn = QToolButton()
            btn.setCheckable(True)
            btn.setFixedSize(30, 26)
            btn.setToolTip(f"Kolor {color}")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setStyleSheet(
                "QToolButton{border:1px solid rgba(0,0,0,150); border-radius:8px; background:%s;"
                " padding:0;}"
                "QToolButton:hover{border:1px solid rgba(255,255,255,180);}"
                "QToolButton:checked{border:2px solid #ffe066;}" % color
            )
            btn.clicked.connect(lambda _=False, c=color: self._pick_color(c))
            group.addButton(btn)
            layout.addWidget(btn)
            self._swatches[color] = btn
        custom = QToolButton()
        custom.setObjectName("colorCustom")
        custom.setIcon(self._glyphs["dots"])
        custom.setIconSize(QSize(16, 16))
        custom.setToolTip("W\u0142asny kolor\u2026")
        custom.setFixedSize(30, 26)
        custom.setCursor(Qt.CursorShape.PointingHandCursor)
        custom.setStyleSheet(
            "QToolButton{background: rgba(255,255,255,12); border:1px solid rgba(255,255,255,60);"
            " border-radius:8px; padding:0;}"
            "QToolButton:hover{background: rgba(255,255,255,30); border-color:#ffe066;}"
        )
        custom.clicked.connect(self._pick_custom_color)
        layout.addWidget(custom)
        layout.addStretch(1)
        self._swatches[config.DEFAULT_COLOR].setChecked(True)
        return row

    def _slider_row(self, name: str, minimum: int, maximum: int, value: int, signal, suffix: str = " px"):
        row = QWidget()
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        label = QLabel(name)
        label.setFixedWidth(62)
        slider = QSlider(Qt.Orientation.Horizontal)
        slider.setRange(minimum, maximum)
        slider.setValue(value)
        value_label = QLabel(f"{value}{suffix}")
        value_label.setFixedWidth(48)
        value_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        slider.sliderPressed.connect(self.gestureStarted.emit)
        slider.sliderReleased.connect(self.gestureEnded.emit)

        def on_change(v: int, target=value_label, emit=signal, unit=suffix) -> None:
            target.setText(f"{v}{unit}")
            emit.emit(v)

        slider.valueChanged.connect(on_change)
        layout.addWidget(label)
        layout.addWidget(slider, 1)
        layout.addWidget(value_label)
        return slider, value_label, row

    def _row_actions(self) -> QWidget:
        row = QWidget()
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        self._undo_btn = self._action("undo", "Cofnij  (Ctrl+Z)", self.undoRequested)
        self._redo_btn = self._action("redo", "Pon\u00f3w  (Ctrl+Shift+Z)", self.redoRequested)
        self._delete_btn = self._action("trash", "Usu\u0144 zaznaczone  (Del)", self.deleteRequested)
        self._save_btn = self._action("save", "Zapisz teraz  (Ctrl+S)", self.saveRequested)
        export_btn = self._action("download", "Zapisz kopię z notatkami  (Ctrl+E)", self.exportRequested)
        fit_btn = self._action("fit", "Dopasuj do okna  (Ctrl+0)", self.fitRequested)
        for btn in (self._undo_btn, self._redo_btn, self._delete_btn, self._save_btn, export_btn, fit_btn):
            layout.addWidget(btn)
        self._delete_btn.setEnabled(False)
        return row

    def _action(self, glyph: str, tip: str, signal) -> QToolButton:
        btn = QToolButton()
        btn.setIcon(self._glyphs[glyph])
        btn.setIconSize(QSize(18, 18))
        btn.setToolTip(tip)
        btn.setFixedHeight(30)
        btn.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.clicked.connect(signal.emit)
        return btn

    def _update_badge(self) -> QToolButton:
        btn = QToolButton()
        btn.setObjectName("update")
        btn.setIcon(self._glyphs["download"])
        btn.setIconSize(QSize(14, 14))
        btn.setText("Aktualizacja")
        btn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        btn.setFixedHeight(28)
        btn.clicked.connect(self.updateRequested.emit)
        btn.hide()
        return btn

    def _hint(self) -> QWidget:
        holder = QWidget()
        layout = QVBoxLayout(holder)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        label = QLabel()
        label.setObjectName("hint")
        label.setWordWrap(True)
        label.hide()
        self._hint_label = label
        layout.addWidget(label)

        self._relink_btn = QToolButton()
        self._relink_btn.setText("Wska\u017c orygina\u0142\u2026")
        self._relink_btn.setToolTip("Wska\u017c zdj\u0119cie bez notatek, aby odblokowa\u0107 edycj\u0119")
        self._relink_btn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        self._relink_btn.setFixedHeight(28)
        self._relink_btn.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._relink_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._relink_btn.clicked.connect(self.relinkRequested.emit)
        self._relink_btn.hide()
        layout.addWidget(self._relink_btn)
        return holder

    def _signature_label(self) -> QLabel:
        """Author signature in the panel; clicking it opens the About box"""
        label = QLabel(config.AUTHOR_LINE)
        label.setObjectName("signature")
        label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        label.setCursor(Qt.CursorShape.PointingHandCursor)
        label.setToolTip(
            f"{config.APP_NAME} {config.VERSION} \u2014 autor: {config.AUTHOR}\n"
            "Kliknij, aby zobaczy\u0107 szczeg\u00f3\u0142y."
        )
        label.mousePressEvent = self._show_about          # type: ignore[method-assign]
        return label

    def _show_about(self, event=None) -> None:
        QMessageBox.about(
            self,
            f"O programie \u2014 {config.APP_NAME}",
            f"<b>{config.APP_NAME} {config.VERSION}</b><br><br>"
            f"Program i kod \u017ar\u00f3d\u0142owy: <b>{config.AUTHOR}</b><br>"
            f"{config.COPYRIGHT}<br>"
            f"<a href=\"{config.PROJECT_URL}\">{config.PROJECT_URL}</a><br><br>"
            "Narz\u0119dzie do b\u0142yskawicznego notowania na zdj\u0119ciach i mapach, "
            "tak\u017ce powy\u017cej 10 000 px.<br><br>"
            "Notatki s\u0105 zapisywane jako obiekty (plik .json), dzi\u0119ki czemu mo\u017cna je "
            "przesuwa\u0107, zmienia\u0107 i gumowa\u0107 tak\u017ce po ponownym uruchomieniu programu. "
            "Podpis autora jest te\u017c wpisywany w metadane ka\u017cdego zapisanego pliku.",
        )

    # --- state ------------------------------------------------------------
    def _pick_color(self, color: str) -> None:
        self.gestureStarted.emit()
        self._current_color = color
        self.colorChanged.emit(color)
        self.gestureEnded.emit()

    def _pick_custom_color(self) -> None:
        chosen = QColorDialog.getColor(QColor(self._current_color), self, "Kolor notatki")
        if not chosen.isValid():
            return
        color = chosen.name()
        self._current_color = color
        for btn in self._swatches.values():
            btn.setChecked(False)
        self.gestureStarted.emit()
        self.colorChanged.emit(color)
        self.gestureEnded.emit()

    def set_tool(self, tool: str) -> None:
        btn = self._tool_buttons.get(tool)
        if btn is not None:
            btn.setChecked(True)

    def set_color(self, color: str, block: bool = True) -> None:
        self._current_color = color
        for value, btn in self._swatches.items():
            btn.setChecked(value.lower() == color.lower())

    def set_values(self, width: Optional[int] = None, size: Optional[int] = None,
                   angle: Optional[float] = None, color: Optional[str] = None) -> None:
        """Set the sliders without emitting signals (sync with the selected annotation)"""
        if width is not None:
            self._width_slider.blockSignals(True)
            self._width_slider.setValue(int(width))
            self._width_label.setText(f"{int(width)} px")
            self._width_slider.blockSignals(False)
        if size is not None:
            self._size_slider.blockSignals(True)
            self._size_slider.setValue(int(size))
            self._size_label.setText(f"{int(size)} px")
            self._size_slider.blockSignals(False)
        if angle is not None:
            self._angle_slider.blockSignals(True)
            self._angle_slider.setValue(int(angle) % 360)
            self._angle_label.setText(f"{int(angle) % 360}\u00b0")
            self._angle_slider.blockSignals(False)
        if color:
            self.set_color(color)

    def set_can_undo(self, undo: bool, redo: bool) -> None:
        self._undo_btn.setEnabled(undo)
        self._redo_btn.setEnabled(redo)

    def set_has_selection(self, has: bool) -> None:
        self._delete_btn.setEnabled(has)

    def set_update(self, version: Optional[str]) -> None:
        """Show the update pill when a newer release exists"""
        if version:
            self._update_btn.setText(f"Aktualizacja {version}")
            self._update_btn.setToolTip(f"Dostępna nowa wersja {version} – kliknij, aby zainstalować")
            self._update_btn.show()
        else:
            self._update_btn.hide()

    def set_notice(self, text: str) -> None:
        """Small warning under the actions (for example: notes are baked in)"""
        if text:
            self._hint_label.setText(text)
            self._hint_label.show()
        else:
            self._hint_label.hide()

    def set_relink(self, label: Optional[str]) -> None:
        """Show the "pick the original" button, or hide it with None"""
        if label:
            self._relink_btn.setText(label)
            self._relink_btn.show()
        else:
            self._relink_btn.hide()

    def set_state(self, state: str, detail: str = "") -> None:
        """state: idle | dirty | saving | saved | error"""
        mapping = {
            "idle": ("\u25cf", "#7a7f8a", "Brak zmian do zapisania"),
            "dirty": ("\u25cf", "#ffd400", "Zmiany czekaj\u0105 na zapis\u2026"),
            "saving": ("\u25cf", "#ffd400", "Zapisuj\u0119\u2026"),
            "saved": ("\u25cf", "#6ee27a", "Zapisane na dysku"),
            "error": ("\u25cf", "#ff5f56", "B\u0142\u0105d zapisu!"),
        }
        glyph, color, tip = mapping.get(state, mapping["idle"])
        self._state.setText(glyph)
        self._state.setStyleSheet(f"color:{color};")
        self._state.setToolTip(f"{tip}\n{detail}".strip())


class RecentPopup(QWidget):
    """List of recently edited images (opened from the bubble in the top-left corner)"""

    openRequested = Signal(str)          # path to open
    pickRequested = Signal()             # pick a file from disk
    folderRequested = Signal()           # reveal the workspace folder
    renameRequested = Signal(object)     # RecentEntry
    duplicateRequested = Signal(object)  # RecentEntry
    deleteRequested = Signal(object)     # RecentEntry
    revealRequested = Signal(object)     # RecentEntry

    def __init__(self, parent=None):
        super().__init__(parent, Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint)
        self.setObjectName("recent")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setFixedWidth(392)
        self.setStyleSheet(
            "#recent { background: rgba(17,18,22,246); border: 1px solid rgba(255,255,255,38);"
            " border-radius: 16px; }"
            "#recent QLabel#head { color: #8e97a6; font-size: 10px; font-weight: 700;"
            " letter-spacing: 2px; }"
            "#recent QLabel#empty { color: #7b8391; font-size: 12px; padding: 6px 4px; }"
            "#recent QWidget#row:hover { background: rgba(255,255,255,0); }"
            "#recent QToolButton#main { color:#eceef2; background: transparent; border: none;"
            " border-radius: 10px; padding: 6px 8px; font-size: 12px; text-align: left; }"
            "#recent QToolButton#main:hover { background: rgba(255,255,255,26); }"
            "#recent QToolButton#more { color:#9aa1ae; background: transparent; border: none;"
            " border-radius: 8px; padding: 4px; }"
            "#recent QToolButton#more::menu-indicator { image: none; width: 0px; }"
            "#recent QToolButton#more:hover { background: rgba(255,255,255,30); color:#fff; }"
            "#recent QToolButton#plain { color:#dfe2e8; background: transparent; border: none;"
            " border-radius: 10px; padding: 7px 10px; font-size: 12px; text-align: left; }"
            "#recent QToolButton#plain:hover { background: rgba(255,255,255,26); }"
            "#recent QFrame#line { background: rgba(255,255,255,24); max-height: 1px; border:none; }"
        )
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(12, 11, 12, 11)
        self._layout.setSpacing(2)
        self._glyphs = icons.cache()

    # --- building ---------------------------------------------------------
    def _clear(self) -> None:
        while self._layout.count():
            item = self._layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

    def set_entries(self, entries: List[storage.RecentEntry]) -> None:
        self._clear()

        head = QHBoxLayout()
        head.setContentsMargins(6, 0, 6, 6)
        title = QLabel("OSTATNIE ZDJ\u0118CIA")
        title.setObjectName("head")
        head.addWidget(title)
        head.addStretch(1)
        holder = QWidget()
        holder.setLayout(head)
        self._layout.addWidget(holder)

        if not entries:
            empty = QLabel("Nic jeszcze nie by\u0142o edytowane.")
            empty.setObjectName("empty")
            self._layout.addWidget(empty)

        for entry in entries:
            self._layout.addWidget(self._row(entry))

        line = QFrame()
        line.setObjectName("line")
        line.setFrameShape(QFrame.Shape.HLine)
        line.setFixedHeight(1)
        self._layout.addWidget(line)

        pick = QToolButton()
        pick.setObjectName("plain")
        pick.setText("Otw\u00f3rz zdj\u0119cie\u2026    Ctrl+O")
        pick.setCursor(Qt.CursorShape.PointingHandCursor)
        pick.clicked.connect(self._emit_pick)
        self._layout.addWidget(pick)

        folder = QToolButton()
        folder.setObjectName("plain")
        folder.setText("Poka\u017c folder projektu")
        folder.setCursor(Qt.CursorShape.PointingHandCursor)
        folder.clicked.connect(self._emit_folder)
        self._layout.addWidget(folder)

    def _row(self, entry: storage.RecentEntry) -> QWidget:
        row = QWidget()
        row.setObjectName("row")
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        main = QToolButton()
        main.setObjectName("main")
        main.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        main.setIconSize(QSize(76, 56))
        thumb = storage.thumb_pixmap(entry)
        if thumb is not None:
            main.setIcon(QIcon(thumb))
        status = "\u2713 orygina\u0142" if entry.source and entry.source.exists() else "projekt"
        if entry.baked:
            status = "notatki wypalone"
        stamp = entry.saved_at or "\u2014"
        title = entry.display_name
        main.setText(f"{title}\n{stamp}   \u00b7   {status}")
        main.setToolTip(f"{entry.open_target}\nKliknij, aby otworzy\u0107.")
        main.setCursor(Qt.CursorShape.PointingHandCursor)
        main.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        target = str(entry.open_target)
        main.clicked.connect(lambda _=False, p=target: self._emit_open(p))
        layout.addWidget(main, 1)

        more = QToolButton()
        more.setObjectName("more")
        more.setIcon(self._glyphs["dots"])
        more.setIconSize(QSize(18, 18))
        more.setFixedSize(30, 30)
        more.setCursor(Qt.CursorShape.PointingHandCursor)
        more.setToolTip("Wi\u0119cej opcji")
        more.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        more.setMenu(self._entry_menu(entry))
        layout.addWidget(more, 0, Qt.AlignmentFlag.AlignVCenter)
        return row

    def _entry_menu(self, entry: storage.RecentEntry) -> QMenu:
        menu = QMenu(self)
        menu.setStyleSheet(
            "QMenu { background: #1b1d22; color: #e8e9ed; border: 1px solid rgba(255,255,255,34);"
            " padding: 6px; border-radius: 10px; }"
            "QMenu::item { padding: 6px 22px 6px 26px; border-radius: 6px; }"
            "QMenu::item:selected { background: rgba(255,212,0,52); }"
            "QMenu::separator { height: 1px; background: rgba(255,255,255,26); margin: 5px 8px; }"
        )
        open_action = menu.addAction(self._glyphs["image"], "Otw\u00f3rz")
        open_action.triggered.connect(lambda: self._emit_open(str(entry.open_target)))
        rename = menu.addAction(self._glyphs["pen"], "Zmie\u0144 nazw\u0119\u2026")
        rename.triggered.connect(lambda: self._emit(entry, self.renameRequested))
        duplicate = menu.addAction(self._glyphs["copy"], "Duplikuj (kopia robocza)")
        duplicate.triggered.connect(lambda: self._emit(entry, self.duplicateRequested))
        reveal = menu.addAction(self._glyphs["folder"], "Poka\u017c w folderze")
        reveal.setEnabled(entry.source is not None and entry.source.exists())
        reveal.triggered.connect(lambda: self._emit(entry, self.revealRequested))
        menu.addSeparator()
        remove = menu.addAction(self._glyphs["trash"], "Usu\u0144 zdj\u0119cie i notatki\u2026")
        remove.triggered.connect(lambda: self._emit(entry, self.deleteRequested))
        return menu

    # --- signals ----------------------------------------------------------
    def _emit(self, entry: storage.RecentEntry, signal) -> None:
        self.close()
        signal.emit(entry)

    def _emit_open(self, path: str) -> None:
        self.close()
        self.openRequested.emit(path)

    def _emit_pick(self) -> None:
        self.close()
        self.pickRequested.emit()

    def _emit_folder(self) -> None:
        self.close()
        self.folderRequested.emit()

    def popup_at(self, global_pos: QPoint) -> None:
        self.adjustSize()
        self.move(global_pos)
        self.show()


class RecentBubble(QToolButton):
    """Round bubble in the top-left corner: thumbnail of the most recently edited image"""

    clickedBubble = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(56, 56)
        self.setIconSize(QSize(44, 44))
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("Ostatnio edytowane zdj\u0119cia")
        self.setStyleSheet(
            "QToolButton{background: rgba(19,20,24,230); border:1px solid rgba(255,255,255,70);"
            " border-radius: 28px; padding: 5px;}"
            "QToolButton:hover{background: rgba(45,47,54,245); border:1px solid #ffd400;}"
        )
        self.setIcon(self._fallback_icon())
        self.clicked.connect(self.clickedBubble.emit)

    @staticmethod
    def _fallback_icon() -> QIcon:
        pix = QPixmap(44, 44)
        pix.fill(Qt.GlobalColor.transparent)
        return QIcon(pix)

    def set_thumbnail(self, pixmap: Optional[QPixmap]) -> None:
        self.setIcon(QIcon(pixmap) if pixmap is not None else self._fallback_icon())
