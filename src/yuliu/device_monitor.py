"""OS-level microphone device change notifications for the desktop UI.

QMediaDevices reports input-device additions and removals on Windows and
macOS. Actual capture and PortAudio rescans stay in audio.py; this module only
coalesces bursts of OS notifications into one change request.
"""
from __future__ import annotations

from PySide6.QtCore import QObject, QTimer, Signal

try:
    from PySide6.QtMultimedia import QMediaDevices
except Exception:  # pragma: no cover - QtMultimedia may be absent in minimal builds
    QMediaDevices = None  # type: ignore[assignment]


class AudioDeviceMonitor(QObject):
    """Emit one changed signal after a burst of input-device notifications."""

    changed = Signal()

    def __init__(self, parent: QObject | None = None, *, media=None, debounce_ms: int = 400):
        super().__init__(parent)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(max(0, int(debounce_ms)))
        self._timer.timeout.connect(self.changed.emit)
        if media is None and QMediaDevices is not None:
            try:
                media = QMediaDevices(self)
            except Exception:
                media = None
        self._media = media
        signal = getattr(media, "audioInputsChanged", None) if media is not None else None
        if signal is not None:
            signal.connect(self._schedule)

    @property
    def available(self) -> bool:
        return self._media is not None and hasattr(self._media, "audioInputsChanged")

    def _schedule(self) -> None:
        self._timer.start()
