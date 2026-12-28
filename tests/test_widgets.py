from PySide6.QtWidgets import QComboBox

from yuliu.main_window import _NoWheelComboBox
from yuliu.theme import stylesheet


class FakeWheelEvent:
    def __init__(self):
        self.ignored = False

    def ignore(self):
        self.ignored = True


def test_microphone_combo_is_a_combo_that_ignores_mouse_wheel():
    assert issubclass(_NoWheelComboBox, QComboBox)
    event = FakeWheelEvent()
    _NoWheelComboBox.wheelEvent(object(), event)
    assert event.ignored


def test_message_box_uses_dark_surface_with_readable_text_and_buttons():
    qss = stylesheet()
    assert "QMessageBox {" in qss and "background: #111A2D;" in qss
    assert "QMessageBox QLabel {" in qss and "color: #F2F7FF;" in qss
    assert "QMessageBox QCheckBox { color: #D5E3F6; }" in qss
    assert "QMessageBox QPushButton {" in qss and "color: #DCEBFF;" in qss
