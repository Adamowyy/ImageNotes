"""Vector icons drawn with QPainter: one weight, one grid, no emoji fallbacks.

Every glyph lives on a 24x24 grid and is drawn with round caps, so the panel
looks the same on Windows 10 and 11 and at any DPI. Icons come in two inks:
light for the normal state and dark for the "checked" state, where the button
turns yellow.
"""

from __future__ import annotations

from typing import Dict, Tuple

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap

GRID = 24.0
INK = "#eceef2"          # normal glyph
INK_ON = "#16171b"       # glyph on the yellow "checked" background
STROKE = 1.9
DARK_DPR = 2.0


def _pen(color: QColor, width: float = STROKE) -> QPen:
    pen = QPen(color, width)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    return pen


def _line(painter: QPainter, *points: Tuple[float, float]) -> None:
    path = QPainterPath(QPointF(*points[0]))
    for x, y in points[1:]:
        path.lineTo(x, y)
    painter.drawPath(path)


def _draw(painter: QPainter, name: str, color: QColor) -> None:
    painter.setPen(_pen(color))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

    if name == "select":                       # mouse pointer
        path = QPainterPath(QPointF(6.5, 3.0))
        for x, y in ((6.5, 18.4), (10.0, 14.9), (12.6, 21.0),
                     (15.2, 19.8), (12.7, 13.9), (17.6, 13.9)):
            path.lineTo(x, y)
        path.closeSubpath()
        painter.setBrush(color)
        painter.setPen(_pen(color, 1.1))
        painter.drawPath(path)
    elif name == "text":                       # a capital T
        _line(painter, (5.0, 4.6), (19.0, 4.6))
        _line(painter, (12.0, 4.6), (12.0, 19.4))
    elif name == "arrow":
        _line(painter, (5.0, 19.0), (18.2, 5.8))
        _line(painter, (12.4, 5.4), (18.6, 5.4), (18.6, 11.6))
    elif name == "cross":
        _line(painter, (6.0, 6.0), (18.0, 18.0))
        _line(painter, (18.0, 6.0), (6.0, 18.0))
    elif name == "check":
        _line(painter, (4.8, 12.8), (9.6, 18.0), (19.2, 6.0))
    elif name == "pen":                        # pencil
        path = QPainterPath(QPointF(4.2, 19.8))
        for x, y in ((5.6, 14.6), (15.4, 4.4), (19.6, 8.6), (9.8, 18.4)):
            path.lineTo(x, y)
        path.closeSubpath()
        painter.drawPath(path)
        _line(painter, (13.4, 6.6), (17.6, 10.8))
    elif name == "eraser":
        painter.save()
        painter.translate(11.6, 12.6)
        painter.rotate(-32.0)
        painter.drawRoundedRect(QRectF(-7.4, -4.2, 14.8, 8.4), 1.8, 1.8)
        _line(painter, (0.8, -4.2), (0.8, 4.2))
        painter.restore()
    elif name == "undo":
        _line(painter, (5.0, 10.0), (9.4, 5.6))
        _line(painter, (5.0, 10.0), (9.4, 14.4))
        path = QPainterPath(QPointF(5.2, 10.0))
        path.lineTo(13.0, 10.0)
        path.cubicTo(18.4, 10.0, 19.4, 13.4, 19.4, 16.2)
        painter.drawPath(path)
    elif name == "redo":
        _line(painter, (19.0, 10.0), (14.6, 5.6))
        _line(painter, (19.0, 10.0), (14.6, 14.4))
        path = QPainterPath(QPointF(18.8, 10.0))
        path.lineTo(11.0, 10.0)
        path.cubicTo(5.6, 10.0, 4.6, 13.4, 4.6, 16.2)
        painter.drawPath(path)
    elif name == "trash":
        _line(painter, (4.6, 7.0), (19.4, 7.0))
        _line(painter, (9.4, 7.0), (9.4, 4.4), (14.6, 4.4), (14.6, 7.0))
        path = QPainterPath(QPointF(6.6, 7.0))
        for x, y in ((6.6, 19.6), (17.4, 19.6), (17.4, 7.0)):
            path.lineTo(x, y)
        painter.drawPath(path)
        _line(painter, (10.4, 10.6), (10.4, 16.4))
        _line(painter, (13.6, 10.6), (13.6, 16.4))
    elif name == "save":                       # floppy disk
        path = QPainterPath(QPointF(5.0, 4.4))
        for x, y in ((15.6, 4.4), (19.2, 8.0), (19.2, 19.6), (5.0, 19.6)):
            path.lineTo(x, y)
        path.closeSubpath()
        painter.drawPath(path)
        painter.drawRect(QRectF(8.6, 4.4, 6.8, 4.6))
        painter.drawRect(QRectF(8.0, 13.4, 8.4, 6.2))
    elif name == "fit":
        _line(painter, (4.2, 8.6), (4.2, 4.4), (8.4, 4.4))
        _line(painter, (15.6, 4.4), (19.8, 4.4), (19.8, 8.6))
        _line(painter, (19.8, 15.4), (19.8, 19.6), (15.6, 19.6))
        _line(painter, (8.4, 19.6), (4.2, 19.6), (4.2, 15.4))
    elif name == "dots":
        painter.setBrush(color)
        painter.setPen(Qt.PenStyle.NoPen)
        for x in (5.6, 12.0, 18.4):
            painter.drawEllipse(QPointF(x, 12.0), 1.65, 1.65)
    elif name == "download":
        _line(painter, (12.0, 3.6), (12.0, 15.4))
        _line(painter, (7.8, 11.2), (12.0, 15.4), (16.2, 11.2))
        _line(painter, (4.8, 19.8), (19.2, 19.8))
    elif name == "folder":
        path = QPainterPath(QPointF(4.4, 6.4))
        for x, y in ((9.0, 6.4), (11.2, 9.0), (19.6, 9.0), (19.6, 18.6), (4.4, 18.6)):
            path.lineTo(x, y)
        path.closeSubpath()
        painter.drawPath(path)
    elif name == "close":
        _line(painter, (6.4, 6.4), (17.6, 17.6))
        _line(painter, (17.6, 6.4), (6.4, 17.6))
    elif name == "copy":
        painter.drawRoundedRect(QRectF(9.2, 9.2, 10.4, 10.4), 1.6, 1.6)
        _line(painter, (15.0, 9.2), (15.0, 5.4))
        _line(painter, (15.0, 5.4), (5.4, 5.4), (5.4, 15.0), (9.2, 15.0))
    elif name == "image":
        painter.drawRoundedRect(QRectF(4.2, 5.2, 15.6, 13.6), 1.8, 1.8)
        painter.setBrush(color)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawEllipse(QPointF(9.0, 9.8), 1.5, 1.5)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(_pen(color, STROKE))
        _line(painter, (5.4, 17.4), (10.4, 12.6), (13.6, 15.6), (15.8, 13.4), (18.4, 16.0))
    elif name == "switch":                     # swap / relink
        _line(painter, (4.6, 8.6), (18.2, 8.6))
        _line(painter, (14.8, 5.2), (18.2, 8.6), (14.8, 12.0))
        _line(painter, (19.4, 15.4), (5.8, 15.4))
        _line(painter, (9.2, 12.0), (5.8, 15.4), (9.2, 18.8))


def pixmap(name: str, size: int = 22, color: str = INK, dpr: float = DARK_DPR) -> QPixmap:
    """One icon glyph as a high-DPI pixmap"""
    canvas = max(8, int(round(size * dpr)))
    pm = QPixmap(canvas, canvas)
    pm.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pm)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.scale(canvas / GRID, canvas / GRID)
    _draw(painter, name, QColor(color))
    painter.end()
    pm.setDevicePixelRatio(dpr)
    return pm


def icon(name: str, size: int = 22) -> QIcon:
    """QIcon with a light glyph for normal and a dark one for the checked state"""
    result = QIcon()
    result.addPixmap(pixmap(name, size, INK), QIcon.Mode.Normal, QIcon.State.Off)
    result.addPixmap(pixmap(name, size, INK_ON), QIcon.Mode.Normal, QIcon.State.On)
    result.addPixmap(pixmap(name, size, "#8b93a1"), QIcon.Mode.Disabled, QIcon.State.Off)
    return result


def cache() -> Dict[str, QIcon]:
    """Pre-built icons for the panel, built once per process"""
    global _CACHE
    if not _CACHE:
        names = ("select", "text", "arrow", "cross", "check", "pen", "eraser", "undo", "redo",
                 "trash", "save", "fit", "dots", "download", "folder", "close", "copy", "image",
                 "switch")
        _CACHE = {name: icon(name) for name in names}
    return _CACHE


_CACHE: Dict[str, QIcon] = {}
