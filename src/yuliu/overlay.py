"""Click-through, non-activating status capsule beside the active text caret."""
from __future__ import annotations

import ctypes
import sys
import time
from ctypes import wintypes

from PySide6.QtCore import QEasingCurve, QPoint, QPointF, QPropertyAnimation, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QGuiApplication, QLinearGradient, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget

from .visuals import paint_orb

WIDTH = 164
HEIGHT = 38
ORB_CENTER_X = 22.0
ORB_RADIUS = 11.0
TEXT_LEFT = 41.0
TEXT_RIGHT_PAD = 10.0


def _win_monitor_rect(x: int, y: int) -> tuple[int, int, int, int] | None:
    try:
        user32 = ctypes.windll.user32

        class POINT(ctypes.Structure):
            _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]

        class RECT(ctypes.Structure):
            _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long),
                        ("right", ctypes.c_long), ("bottom", ctypes.c_long)]

        class MONITORINFO(ctypes.Structure):
            _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", RECT),
                        ("rcWork", RECT), ("dwFlags", wintypes.DWORD)]

        user32.MonitorFromPoint.argtypes = [POINT, wintypes.DWORD]
        user32.MonitorFromPoint.restype = wintypes.HANDLE
        user32.GetMonitorInfoW.argtypes = [wintypes.HANDLE, ctypes.POINTER(MONITORINFO)]
        user32.GetMonitorInfoW.restype = wintypes.BOOL
        monitor = user32.MonitorFromPoint(POINT(int(x), int(y)), 2)
        if not monitor:
            return None
        mi = MONITORINFO()
        mi.cbSize = ctypes.sizeof(MONITORINFO)
        if not user32.GetMonitorInfoW(monitor, ctypes.byref(mi)):
            return None
        r = mi.rcMonitor
        return int(r.left), int(r.top), int(r.right), int(r.bottom)
    except Exception:
        return None


def physical_to_qt(x: int, y: int, height: int) -> tuple[int, int, int]:
    """UIA/Win32 return physical pixels; Qt geometry uses logical pixels on Windows."""
    if sys.platform != "win32":
        return int(x), int(y), int(height)
    rect = _win_monitor_rect(x, y)
    if rect is None:
        return int(x), int(y), int(height)
    left, top, right, bottom = rect
    rw, rh = max(1, right - left), max(1, bottom - top)
    candidates = []
    for screen in QGuiApplication.screens():
        g = screen.geometry()
        if g.width() <= 0 or g.height() <= 0:
            continue
        if abs(g.width() - rw) <= 3 and abs(g.height() - rh) <= 3:
            candidates.append((0, screen, g, rw / g.width(), rh / g.height()))
        else:
            dpr = float(screen.devicePixelRatio())
            if abs(g.width() * dpr - rw) <= 3 and abs(g.height() * dpr - rh) <= 3:
                score = abs(g.x() - round(left / dpr)) + abs(g.y() - round(top / dpr))
                candidates.append((score, screen, g, dpr, dpr))
    if not candidates:
        screen = QGuiApplication.primaryScreen()
        if screen is None:
            return int(x), int(y), int(height)
        g = screen.geometry()
        sx = max(0.01, g.width() / max(1, rw))
        sy = max(0.01, g.height() / max(1, rh))
        candidates.append((0, screen, g, 1.0 / sx, 1.0 / sy))
    _, screen, g, sx, sy = min(candidates, key=lambda item: item[0])
    lx = g.x() + (x - left) / max(0.01, sx)
    ly = g.y() + (y - top) / max(0.01, sy)
    return int(round(lx)), int(round(ly)), max(16, int(round(height / max(0.01, sy))))


def _short_reason(reason: str) -> str:
    reason = (reason or "").strip()
    if "密码" in reason or "安全" in reason:
        return "密码框不支持听写"
    if "可编辑" in reason or "输入框" in reason or "焦点" in reason:
        return "当前不在输入框内"
    if "无法读取" in reason or "权限" in reason:
        return "无法读取输入焦点"
    reason = reason.split("（")[0].strip()
    return (reason[:8] + "…") if len(reason) > 9 else (reason or "未开始听写")


class FloatingOverlay(QWidget):
    def __init__(self, controller):
        # Unlike a tool window, a tooltip can be shown over another app
        # without becoming the active window when dictation starts.
        panel_type = Qt.WindowType.ToolTip if sys.platform == "darwin" else Qt.WindowType.Tool
        flags = (
            panel_type
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.WindowTransparentForInput
            | getattr(Qt.WindowType, "WindowDoesNotAcceptFocus", Qt.WindowType.Tool)
        )
        super().__init__(None, flags)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setFixedSize(WIDTH, HEIGHT)
        self.setWindowTitle("语流状态")
        self._controller = controller
        self._state = "idle"
        self._phase = 0.0
        self._level = 0.0
        self._level_target = 0.0
        self._anchor: tuple[int, int, int] | None = None
        self._logical_anchor: tuple[int, int, int] | None = None
        self._notice_text = ""
        self._notice_until = 0.0
        self._sparkle_until = 0.0
        self._fade = QPropertyAnimation(self, b"windowOpacity", self)
        self._fade.setDuration(190)
        self._fade.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._fade.finished.connect(self._on_fade_finished)
        self._timer = QTimer(self)
        self._timer.setInterval(33)
        self._timer.timeout.connect(self._tick)
        controller.state_changed.connect(self._on_state)
        controller.level_changed.connect(self._on_level)
        controller.anchor_changed.connect(self._on_anchor)
        controller.rejected.connect(self._on_rejected)
        controller.correction_event.connect(self._on_correction)

    # -- signals from controller ----------------------------------------
    def _on_state(self, state: str) -> None:
        self._state = state
        if state in ("listening", "finalizing"):
            self._notice_text = ""
            self._notice_until = 0.0
            self._fade.stop()
            self.setWindowOpacity(1.0)
            self._present()
        elif state == "idle":
            if self._notice_until > time.monotonic():
                return
            self._fade_out()

    def _on_level(self, level: float) -> None:
        self._level_target = max(0.0, min(1.0, float(level)))

    def _on_anchor(self, x: int, y: int, height: int) -> None:
        self._anchor = (int(x), int(y), int(height))
        self._logical_anchor = physical_to_qt(int(x), int(y), int(height))
        if self._state in ("listening", "finalizing"):
            self._present()

    def _on_rejected(self, x: int, y: int, height: int, reason: str) -> None:
        if x == 0 and y == 0:
            cursor = self.cursor().pos()
            self._logical_anchor = (cursor.x() + 12, cursor.y() + 12, 24)
        else:
            self._logical_anchor = physical_to_qt(x, y, height)
        self._notice_text = _short_reason(reason)
        self._notice_until = time.monotonic() + 2.0
        self._state = "rejected"
        self._notice_until_check = time.monotonic()
        self._fade.stop()
        self.setWindowOpacity(1.0)
        self._present()

    def _on_correction(self, accepted: bool, reason: str, _latency: float) -> None:
        if accepted and reason not in ("unchanged", "empty"):
            self._sparkle_until = time.monotonic() + 0.45
            if self.isVisible():
                self.update()

    # -- geometry --------------------------------------------------------
    def _present(self) -> None:
        if self._logical_anchor is None:
            return
        self._position()
        if not self.isVisible():
            self.show()
        # On macOS the topmost, non-activating panel is already above the
        # target. Do not reorder it on every caret refresh.
        if sys.platform != "darwin":
            try:
                self.raise_()
            except Exception:
                pass
        if not self._timer.isActive():
            self._timer.start()
        self.update()

    def _position(self) -> None:
        if self._logical_anchor is None:
            return
        x, y, height = self._logical_anchor
        point = QPoint(int(x), int(y))
        screen = QGuiApplication.screenAt(point) or QGuiApplication.primaryScreen()
        if screen is None:
            return
        avail = screen.availableGeometry()
        px = x + 18
        py = y + height + 10
        if px + self.width() > avail.right() - 4:
            px = x - self.width() - 14
        if px < avail.left() + 4:
            px = avail.left() + 8
        if py + self.height() > avail.bottom() - 4:
            py = y - self.height() - 10
        py = max(avail.top() + 6, min(py, avail.bottom() - self.height() - 6))
        self.move(int(px), int(py))

    # -- animation -------------------------------------------------------
    def _tick(self) -> None:
        now = time.monotonic()
        if self._state in ("listening", "finalizing"):
            self._phase += 0.085 + self._level * 0.08
        self._level = self._level * 0.62 + self._level_target * 0.38
        if self._state == "rejected" and now >= self._notice_until:
            self._state = "idle"
            self._fade_out()
        self.update()

    def _fade_out(self) -> None:
        if not self.isVisible():
            self._timer.stop()
            return
        self._fade.stop()
        self._fade.setStartValue(float(self.windowOpacity()))
        self._fade.setEndValue(0.0)
        self._fade.start()

    def _on_fade_finished(self) -> None:
        if self._state == "idle":
            self.hide()
            self._timer.stop()
            self.setWindowOpacity(1.0)

    # -- painting --------------------------------------------------------
    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w, h = self.width(), self.height()
        path = QPainterPath()
        path.addRoundedRect(QRectF(1.0, 1.0, w - 2.0, h - 2.0), h / 2.0, h / 2.0)
        gradient = QLinearGradient(0, 0, w, h)
        if self._state == "rejected":
            gradient.setColorAt(0.0, QColor(37, 24, 28, 244))
            gradient.setColorAt(1.0, QColor(25, 17, 25, 244))
            border = QColor(255, 141, 141, 100)
        elif self._state == "finalizing":
            gradient.setColorAt(0.0, QColor(19, 25, 49, 244))
            gradient.setColorAt(1.0, QColor(14, 18, 35, 244))
            border = QColor(157, 131, 255, 120)
        else:
            gradient.setColorAt(0.0, QColor(17, 28, 48, 242))
            gradient.setColorAt(1.0, QColor(10, 17, 31, 242))
            border = QColor(99, 228, 255, 75)
        p.setPen(QPen(border, 1.0))
        p.setBrush(gradient)
        p.drawPath(path)

        # A soft top highlight stops the capsule from looking flat.
        highlight = QLinearGradient(0, 0, 0, h * 0.55)
        highlight.setColorAt(0.0, QColor(255, 255, 255, 16))
        highlight.setColorAt(1.0, QColor(255, 255, 255, 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(highlight)
        p.drawPath(path)

        mode = self._state if self._state in ("listening", "finalizing", "rejected") else "ready"
        paint_orb(p, ORB_CENTER_X, h / 2.0, ORB_RADIUS, self._phase, self._level, mode)

        font = QFont()
        font.setFamilies(["Microsoft YaHei UI", "PingFang SC", "Segoe UI"])
        font.setPixelSize(12)
        font.setBold(True)
        p.setFont(font)
        if self._state == "listening":
            text, color = "正在聆听", QColor("#EAF8FF")
        elif self._state == "finalizing":
            text, color = "正在收尾", QColor("#EEE8FF")
        elif self._state == "rejected":
            text, color = self._notice_text, QColor("#FFD2CF")
        else:
            text, color = "语流", QColor("#DBE8FA")
        p.setPen(color)
        if self._state == "rejected":
            # Unexpected long reasons must not paint outside the mini capsule.
            text = p.fontMetrics().elidedText(
                text, Qt.TextElideMode.ElideRight, int(w - TEXT_LEFT - TEXT_RIGHT_PAD))
        p.drawText(
            QRectF(TEXT_LEFT, 0.0, w - TEXT_LEFT - TEXT_RIGHT_PAD, h),
            Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, text)

        # A small sparkle acknowledges an accepted model correction without
        # changing the listening state or stealing attention.
        if self._sparkle_until > time.monotonic() and self._state == "listening":
            remaining = max(0.0, (self._sparkle_until - time.monotonic()) / 0.45)
            r = 2.2 + (1.0 - remaining) * 1.6
            cx, cy = w - 15.0, 10.5
            star = QPainterPath()
            for i in range(8):
                radius = r if i % 2 == 0 else r * 0.35
                import math
                angle = -math.pi / 2.0 + i * math.pi / 4.0
                point = QPointF(cx + math.cos(angle) * radius, cy + math.sin(angle) * radius)
                if i == 0:
                    star.moveTo(point)
                else:
                    star.lineTo(point)
            star.closeSubpath()
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(160, 244, 255, int(80 + 160 * remaining)))
            p.drawPath(star)
        p.end()
