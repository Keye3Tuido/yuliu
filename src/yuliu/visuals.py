"""Custom-painted animated voice orb used in the window, overlay and tray icon."""
from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QIcon,
    QPainter,
    QPen,
    QPixmap,
    QRadialGradient,
)
from PySide6.QtWidgets import QWidget


def paint_orb(painter: QPainter, cx: float, cy: float, r: float, phase: float,
              level: float, mode: str = "ready") -> None:
    """Draw the Yuliu mark: sound bars inside a glowing cyan-violet orb."""
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    active = mode in ("listening", "finalizing")
    listening = mode == "listening"
    error = mode in ("error", "rejected")

    if active:
        for i, radius in enumerate((r * 1.22, r * 1.42, r * 1.65)):
            alpha = int((20 if listening else 14) / (i + 1) + (level * 34 if listening else 0))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(99, 228, 255, min(105, alpha)))
            painter.drawEllipse(QPointF(cx, cy), radius, radius)

    if error:
        c1, c2, c3 = QColor("#FF9A77"), QColor("#FF5E79"), QColor("#7C1E38")
    else:
        c1, c2, c3 = QColor("#63E4FF"), QColor("#7C9CFF"), QColor("#8C63FF")
    gradient = QRadialGradient(cx - r * 0.33, cy - r * 0.42, r * 1.75)
    gradient.setColorAt(0.0, c1)
    gradient.setColorAt(0.48, c2)
    gradient.setColorAt(1.0, c3)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QBrush(gradient))
    painter.drawEllipse(QPointF(cx, cy), r, r)

    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.setPen(QPen(QColor(255, 255, 255, 62), max(1.0, r * 0.045)))
    painter.drawEllipse(QPointF(cx, cy), r * 0.93, r * 0.93)

    if error:
        font = QFont()
        font.setBold(True)
        font.setPixelSize(max(12, int(r * 1.15)))
        painter.setFont(font)
        painter.setPen(QColor(255, 250, 250, 245))
        painter.drawText(QRectF(cx - r, cy - r * 0.98, r * 2, r * 1.96), Qt.AlignmentFlag.AlignCenter, "!")
    elif mode == "finalizing":
        pen = QPen(QColor(255, 255, 255, 235), max(2.0, r * 0.13))
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)
        rect = QRectF(cx - r * 0.56, cy - r * 0.56, r * 1.12, r * 1.12)
        start = int((phase * 160.0) % 360.0 * 16)
        painter.drawArc(rect, start, 245 * 16)
        pulse = 0.31 + 0.07 * math.sin(phase * 4.0)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(10, 24, 42, 235))
        painter.drawEllipse(QPointF(cx, cy), r * pulse, r * pulse)
    else:
        bar_count = 4
        offsets = (-0.39, -0.13, 0.13, 0.39)
        base_static = (0.39, 0.69, 0.55, 0.84)
        width = r * 0.132
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(7, 20, 36, 232))
        for i in range(bar_count):
            if active:
                wave = 0.5 + 0.5 * math.sin(phase * 3.8 + i * 1.55)
                height = r * (0.27 + wave * (0.35 + min(1.0, max(0.0, level)) * 0.34))
            else:
                height = r * base_static[i]
            height = max(r * 0.22, min(r * 1.04, height))
            x = cx + offsets[i] * r
            bar = QRectF(x - width / 2.0, cy - height / 2.0, width, height)
            painter.drawRoundedRect(bar, width / 2.0, width / 2.0)
    painter.restore()


def make_icon_pixmap(size: int = 128, mode: str = "ready", phase: float = 0.9, level: float = 0.35) -> QPixmap:
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    paint_orb(p, size / 2.0, size / 2.0, size * 0.37, phase, level, mode)
    p.end()
    return pm


def make_icon(mode: str = "ready") -> QIcon:
    icon = QIcon()
    for size in (24, 32, 48, 64, 128, 256):
        icon.addPixmap(make_icon_pixmap(size, mode))
    return icon


class OrbView(QWidget):
    """Window-side animated orb with an optional active pulse."""

    def __init__(self, diameter: int = 112, parent: QWidget | None = None):
        super().__init__(parent)
        self._diameter = diameter
        self.setFixedSize(diameter, diameter)
        self._mode = "ready"
        self._phase = 0.0
        self._level = 0.0
        self._timer = QTimer(self)
        self._timer.setInterval(33)
        self._timer.timeout.connect(self._tick)
        self._timer.start()

    def set_mode(self, mode: str) -> None:
        self._mode = mode
        self.update()

    def set_level(self, level: float) -> None:
        self._level = max(0.0, min(1.0, float(level)))

    def _tick(self) -> None:
        if self._mode in ("listening", "finalizing"):
            self._phase += 0.085 + self._level * 0.08
            self.update()
        else:
            self._level *= 0.85

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        cx = self.width() / 2.0
        cy = self.height() / 2.0
        r = min(self.width(), self.height()) * 0.36
        paint_orb(p, cx, cy, r, self._phase, self._level, self._mode)
        p.end()
