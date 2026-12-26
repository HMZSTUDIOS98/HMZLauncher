"""Crisp vector-drawn QIcons and asset path helpers for HMZLauncher (zero emojis)."""

from __future__ import annotations

import math
import sys
from pathlib import Path

from PyQt6.QtCore import QPointF, QRect, QRectF, Qt
from PyQt6.QtGui import QColor, QFont, QIcon, QPainter, QPainterPath, QPen, QPixmap


if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
    ASSETS_DIR = Path(getattr(sys, "_MEIPASS")) / "hmzlauncher" / "assets"
else:
    ASSETS_DIR = Path(__file__).resolve().parent.parent / "assets"


def get_asset_path(filename: str) -> Path:
    """Return absolute path to an asset file inside hmzlauncher/assets/."""
    return ASSETS_DIR / filename


def _new_canvas(size: int) -> tuple[QPixmap, QPainter]:
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    return pm, p


def _stroke_pen(color: str, width: float = 2.0) -> QPen:
    pen = QPen(QColor(color), width)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    return pen


def make_icon(name: str, color: str = "#c9d1d9", size: int = 24) -> QIcon:
    """Render a crisp antialiased vector QIcon by name."""
    pm, p = _new_canvas(size)
    s = float(size)
    # Scale coordinates from a 24x24 virtual grid
    scale = s / 24.0
    p.scale(scale, scale)

    pen = _stroke_pen(color, 1.9)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)

    if name == "play":
        path = QPainterPath()
        path.moveTo(7.5, 5.2)
        path.lineTo(18.8, 12.0)
        path.lineTo(7.5, 18.8)
        path.closeSubpath()
        p.setBrush(QColor(color))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawPath(path)

    elif name == "cube":
        # Isometric cube (Versions & Mods)
        top = QPainterPath()
        top.moveTo(12, 3)
        top.lineTo(20, 7.5)
        top.lineTo(12, 12)
        top.lineTo(4, 7.5)
        top.closeSubpath()
        p.drawPath(top)
        p.drawLine(QPointF(4, 7.5), QPointF(4, 16.5))
        p.drawLine(QPointF(4, 16.5), QPointF(12, 21))
        p.drawLine(QPointF(12, 12), QPointF(12, 21))
        p.drawLine(QPointF(20, 7.5), QPointF(20, 16.5))
        p.drawLine(QPointF(20, 16.5), QPointF(12, 21))

    elif name == "user":
        p.drawEllipse(QRectF(8.2, 4.0, 7.6, 7.6))
        arc = QPainterPath()
        arc.moveTo(4.5, 20.0)
        arc.cubicTo(4.5, 15.2, 8.0, 14.0, 12.0, 14.0)
        arc.cubicTo(16.0, 14.0, 19.5, 15.2, 19.5, 20.0)
        p.drawPath(arc)

    elif name == "settings":
        # Clean gear
        p.drawEllipse(QRectF(9.0, 9.0, 6.0, 6.0))
        p.drawEllipse(QRectF(5.5, 5.5, 13.0, 13.0))
        for i in range(8):
            angle = math.radians(i * 45)
            x1 = 12.0 + math.cos(angle) * 6.8
            y1 = 12.0 + math.sin(angle) * 6.8
            x2 = 12.0 + math.cos(angle) * 9.5
            y2 = 12.0 + math.sin(angle) * 9.5
            p.drawLine(QPointF(x1, y1), QPointF(x2, y2))

    elif name == "terminal":
        p.drawRoundedRect(QRectF(3.0, 4.5, 18.0, 15.0), 2.5, 2.5)
        p.drawLine(QPointF(6.8, 9.5), QPointF(10.0, 12.0))
        p.drawLine(QPointF(10.0, 12.0), QPointF(6.8, 14.5))
        p.drawLine(QPointF(12.2, 14.5), QPointF(16.8, 14.5))

    elif name == "refresh":
        p.drawArc(QRectF(4.5, 4.5, 15.0, 15.0), 35 * 16, 290 * 16)
        p.drawLine(QPointF(18.2, 5.0), QPointF(19.0, 9.2))
        p.drawLine(QPointF(14.8, 8.6), QPointF(19.0, 9.2))

    elif name == "plus":
        p.drawLine(QPointF(12.0, 5.0), QPointF(12.0, 19.0))
        p.drawLine(QPointF(5.0, 12.0), QPointF(19.0, 12.0))

    elif name == "arrow_left":
        p.drawLine(QPointF(18.5, 12.0), QPointF(5.5, 12.0))
        p.drawLine(QPointF(11.0, 6.5), QPointF(5.5, 12.0))
        p.drawLine(QPointF(11.0, 17.5), QPointF(5.5, 12.0))

    elif name == "gift":
        p.drawRoundedRect(QRectF(3.5, 8.5, 17.0, 3.8), 1.0, 1.0)
        p.drawRoundedRect(QRectF(5.0, 12.3, 14.0, 8.2), 1.2, 1.2)
        p.drawLine(QPointF(12.0, 8.5), QPointF(12.0, 20.5))
        p.drawEllipse(QRectF(7.2, 4.0, 4.8, 4.5))
        p.drawEllipse(QRectF(12.0, 4.0, 4.8, 4.5))

    elif name == "info":
        p.drawEllipse(QRectF(3.5, 3.5, 17.0, 17.0))
        p.drawLine(QPointF(12.0, 11.2), QPointF(12.0, 16.5))
        p.setBrush(QColor(color))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawEllipse(QRectF(10.8, 7.2, 2.4, 2.4))

    elif name == "folder":
        path = QPainterPath()
        path.moveTo(3.5, 6.5)
        path.lineTo(9.5, 6.5)
        path.lineTo(11.5, 8.8)
        path.lineTo(20.5, 8.8)
        path.lineTo(20.5, 18.5)
        path.lineTo(3.5, 18.5)
        path.closeSubpath()
        p.drawPath(path)

    elif name == "trash":
        p.drawLine(QPointF(4.5, 7.0), QPointF(19.5, 7.0))
        p.drawRoundedRect(QRectF(9.0, 4.0, 6.0, 3.0), 1.0, 1.0)
        p.drawRoundedRect(QRectF(6.5, 7.0, 11.0, 13.0), 1.5, 1.5)
        p.drawLine(QPointF(10.0, 10.5), QPointF(10.0, 16.5))
        p.drawLine(QPointF(14.0, 10.5), QPointF(14.0, 16.5))

    elif name == "download":
        p.drawLine(QPointF(12.0, 4.5), QPointF(12.0, 15.0))
        p.drawLine(QPointF(8.0, 11.2), QPointF(12.0, 15.2))
        p.drawLine(QPointF(16.0, 11.2), QPointF(12.0, 15.2))
        p.drawLine(QPointF(4.5, 18.8), QPointF(19.5, 18.8))

    elif name == "check":
        p.drawLine(QPointF(5.0, 12.5), QPointF(10.0, 17.5))
        p.drawLine(QPointF(10.0, 17.5), QPointF(19.0, 7.0))

    elif name == "copy":
        p.drawRoundedRect(QRectF(9.0, 8.5, 11.0, 11.5), 1.8, 1.8)
        p.drawRoundedRect(QRectF(4.0, 4.0, 11.0, 11.5), 1.8, 1.8)

    p.end()
    return QIcon(pm)


def make_elyby_badge(size: int = 34) -> QIcon:
    """Signature Ely.by green badge icon with crisp vector 'E'."""
    pm, p = _new_canvas(size)
    p.setBrush(QColor("#00a86b"))
    p.setPen(Qt.PenStyle.NoPen)
    p.drawRoundedRect(2, 2, size - 4, size - 4, 7, 7)

    # Crisp vector 'E'
    s = float(size)
    p.setBrush(QColor("#ffffff"))
    left = s * 0.30
    top = s * 0.24
    bar_w = s * 0.42
    bar_h = s * 0.115
    stem_w = s * 0.13
    height = s * 0.52
    p.drawRoundedRect(QRectF(left, top, stem_w, height), 1.0, 1.0)
    p.drawRoundedRect(QRectF(left, top, bar_w, bar_h), 1.0, 1.0)
    p.drawRoundedRect(QRectF(left, top + (height - bar_h) / 2.0, bar_w * 0.85, bar_h), 1.0, 1.0)
    p.drawRoundedRect(QRectF(left, top + height - bar_h, bar_w, bar_h), 1.0, 1.0)
    p.end()
    return QIcon(pm)


def make_microsoft_badge(size: int = 34) -> QIcon:
    """Signature 4-color Microsoft grid icon."""
    pm, p = _new_canvas(size)
    pad = 3
    gap = 2
    tile = (size - 2 * pad - gap) // 2
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#f25022"))
    p.drawRect(pad, pad, tile, tile)
    p.setBrush(QColor("#7fba00"))
    p.drawRect(pad + tile + gap, pad, tile, tile)
    p.setBrush(QColor("#00a4ef"))
    p.drawRect(pad, pad + tile + gap, tile, tile)
    p.setBrush(QColor("#ffb900"))
    p.drawRect(pad + tile + gap, pad + tile + gap, tile, tile)
    p.end()
    return QIcon(pm)


def make_round_badge_icon(name: str, bg_hex: str = "#2b323b", fg_hex: str = "#e6edf3", size: int = 34) -> QIcon:
    """Render a vector icon centered inside a sleek circular dark badge."""
    pm, p = _new_canvas(size)
    p.setBrush(QColor(bg_hex))
    p.setPen(QPen(QColor("#3d444d"), 1.2))
    p.drawEllipse(2, 2, size - 4, size - 4)
    inner_size = int(size * 0.58)
    inner_pm = make_icon(name, color=fg_hex, size=inner_size).pixmap(inner_size, inner_size)
    offset = (size - inner_size) // 2
    p.drawPixmap(offset, offset, inner_pm)
    p.end()
    return QIcon(pm)
