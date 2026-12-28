from PySide6.QtWidgets import QComboBox

from yuliu.main_window import _NoWheelComboBox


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
