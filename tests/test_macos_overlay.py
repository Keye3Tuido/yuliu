"""Run in a child: controller tests already own a QCoreApplication."""
import os
import subprocess
import sys

import pytest


@pytest.mark.skipif(sys.platform != "darwin", reason="macOS overlay")
def test_mac_overlay_does_not_activate():
    subprocess.run([sys.executable, __file__], check=True, timeout=15,
                   env={**os.environ, "QT_QPA_PLATFORM": "offscreen",
                        "PYTHONPATH": os.pathsep.join(sys.path)})


if __name__ == "__main__":
    from PySide6.QtCore import QObject, Qt, Signal
    from PySide6.QtWidgets import QApplication, QLineEdit

    from yuliu.overlay import FloatingOverlay

    class Signals(QObject):
        state_changed = Signal(str)
        anchor_changed = Signal(int, int, int)
        level_changed = Signal(float)
        rejected = Signal(int, int, int, str)
        correction_event = Signal(bool, str, float)

    app = QApplication([])
    editor = QLineEdit()
    editor.show()
    app.processEvents()
    assert app.focusWidget() is editor
    signals = Signals()
    panel = FloatingOverlay(signals)
    assert panel.testAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
    assert panel.windowFlags() & Qt.WindowType.WindowDoesNotAcceptFocus
    assert panel.windowFlags() & Qt.WindowType.WindowTransparentForInput
    signals.anchor_changed.emit(90, 115, 18)
    signals.state_changed.emit("listening")
    for x in range(90, 110):
        signals.anchor_changed.emit(x, 115, 18)
        app.processEvents()
        assert panel.isVisible() and app.focusWidget() is editor
    assert (panel.x(), panel.y()) == (127, 143)
    signals.state_changed.emit("finalizing")
    app.processEvents()
    assert app.focusWidget() is editor
    panel.hide()
    editor.close()
