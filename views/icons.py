# File: views/icons.py
# Purpose: Theme-coloured line icons painted in memory (no image assets, no QtSvg).
# Encoding: UTF-8
"""Small line icons drawn with ``QPainter`` instead of shipped as files.

Why painted rather than SVG: ``tools/build_windows.py`` keeps an explicit
allow-list of Qt binaries and refuses to pack anything outside it, so loading
``QtSvg`` would mean changing that gate and re-reviewing the licence surface of
the bundle. Painting keeps the icons in the application's single ink colour,
adds no dependency, and degrades to nothing when an icon is not needed.

Every glyph is drawn on a 16x16 grid and rendered at twice the requested size
with a matching device-pixel ratio, so the strokes stay crisp on high-DPI
screens without any per-size asset.
"""

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap

from views.theme import COLOR_TEXT_SECONDARY

#: Logical drawing grid; glyph coordinates below are expressed on it.
GRID = 16.0

#: Supersampling factor for the rendered pixmap (also its device-pixel ratio).
_SCALE = 2

_STROKE_WIDTH = 1.5


def _painter_for(pixmap, color):
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    pen = QPen(QColor(color), _STROKE_WIDTH)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    return painter


def _draw_save(painter):
    """A floppy disk: the universal 'write this to a file' mark."""
    painter.drawRoundedRect(QRectF(2.0, 2.0, 12.0, 12.0), 2.0, 2.0)
    painter.drawRect(QRectF(5.0, 2.0, 6.0, 3.5))
    painter.drawRect(QRectF(4.5, 9.0, 7.0, 5.0))


def _draw_open(painter):
    """An open folder: 'read a file that already exists'."""
    path = QPainterPath()
    path.moveTo(2.0, 4.5)
    path.lineTo(6.0, 4.5)
    path.lineTo(7.5, 6.5)
    path.lineTo(14.0, 6.5)
    path.lineTo(14.0, 13.0)
    path.lineTo(2.0, 13.0)
    path.closeSubpath()
    painter.drawPath(path)


def _draw_profile(painter):
    """A person bust: reusable party / agent / court records."""
    painter.drawEllipse(QPointF(8.0, 5.5), 2.6, 2.6)
    path = QPainterPath()
    path.moveTo(3.0, 13.5)
    path.quadTo(8.0, 8.2, 13.0, 13.5)
    painter.drawPath(path)


def _draw_help(painter):
    """A question mark in a circle: the usage guide."""
    painter.drawEllipse(QPointF(8.0, 8.0), 6.0, 6.0)
    path = QPainterPath()
    path.moveTo(6.3, 6.4)
    path.cubicTo(6.3, 4.5, 9.8, 4.5, 9.8, 6.6)
    path.cubicTo(9.8, 8.0, 8.0, 8.0, 8.0, 9.5)
    painter.drawPath(path)
    painter.setBrush(painter.pen().color())
    painter.drawEllipse(QPointF(8.0, 11.5), 0.85, 0.85)
    painter.setBrush(Qt.BrushStyle.NoBrush)


def _draw_exit(painter):
    """An arrow leaving a bracket: quit without saving."""
    path = QPainterPath()
    path.moveTo(9.0, 3.0)
    path.lineTo(4.0, 3.0)
    path.lineTo(4.0, 13.0)
    path.lineTo(9.0, 13.0)
    painter.drawPath(path)
    painter.drawLine(QPointF(7.0, 8.0), QPointF(13.5, 8.0))
    head = QPainterPath()
    head.moveTo(11.0, 5.5)
    head.lineTo(13.5, 8.0)
    head.lineTo(11.0, 10.5)
    painter.drawPath(head)


def _draw_arrow_right(painter):
    """A plain forward arrow for the primary call to action."""
    painter.drawLine(QPointF(3.0, 8.0), QPointF(13.0, 8.0))
    head = QPainterPath()
    head.moveTo(9.5, 4.5)
    head.lineTo(13.0, 8.0)
    head.lineTo(9.5, 11.5)
    painter.drawPath(head)


_GLYPHS = {
    "save": _draw_save,
    "open": _draw_open,
    "profile": _draw_profile,
    "help": _draw_help,
    "exit": _draw_exit,
    "arrow-right": _draw_arrow_right,
}

#: Every glyph this module can paint, for tests and callers that want to check.
ICON_NAMES = tuple(sorted(_GLYPHS))


def icon(name, color=COLOR_TEXT_SECONDARY, size=16):
    """Return a ``QIcon`` for *name* drawn in *color*.

    An unknown name yields a null ``QIcon`` rather than raising: a missing
    decoration must never break a page.
    """
    draw = _GLYPHS.get(name)
    if draw is None:
        return QIcon()

    pixmap = QPixmap(int(size * _SCALE), int(size * _SCALE))
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = _painter_for(pixmap, color)
    painter.scale(size * _SCALE / GRID, size * _SCALE / GRID)
    draw(painter)
    painter.end()
    pixmap.setDevicePixelRatio(_SCALE)
    return QIcon(pixmap)
