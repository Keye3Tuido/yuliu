"""One GUI per application data directory, including tray-only sessions."""
from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtCore import QFileSystemWatcher, QLockFile, QTimer


class DesktopInstance:
    def __init__(self, home: Path):
        self._lock = QLockFile(str(home / "desktop.lock"))
        self._lock.setStaleLockTime(0)  # A long-running live process is not stale.
        self._request = home / "show-window.request"

    def acquire(self, *, background: bool) -> bool:
        if self._lock.tryLock(0):
            return True
        if self._lock.error() != QLockFile.LockError.LockFailedError:
            raise OSError("无法锁定语流数据目录")
        if not background:
            # The owner may still be loading Qt. Leave one pending notification.
            self._request.touch(exist_ok=True)
        return False

    def listen(self, show):
        def deliver():
            try:
                self._request.unlink()
            except FileNotFoundError:
                return
            show()

        self._watch = QFileSystemWatcher()
        self._watch.directoryChanged.connect(deliver)
        if not self._watch.addPath(str(self._request.parent)):
            raise OSError("无法监听语流窗口唤起请求")
        QTimer.singleShot(0, deliver)
        if sys.platform == "darwin":
            self._reopen = _install_mac_reopen(show)


def _install_mac_reopen(show):
    # Finder sends a reopen Apple event directly to a running LSUIElement
    # application. It need not invoke our Python launcher a second time.
    import Foundation
    import objc

    class YuliuReopenHandler(Foundation.NSObject):
        @objc.typedSelector(b"v@:@@")
        def reopen_reply_(self, event, reply):
            QTimer.singleShot(0, show)

    handler = YuliuReopenHandler.alloc().init()
    Foundation.NSAppleEventManager.sharedAppleEventManager().setEventHandler_andSelector_forEventClass_andEventID_(
        handler, b"reopen:reply:", int.from_bytes(b"aevt", "big"), int.from_bytes(b"rapp", "big")
    )
    return handler
