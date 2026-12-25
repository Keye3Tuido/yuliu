"""Click-to-capture shortcut button.

The user clicks the button and then presses a real key combination. Nothing is
accepted from free-form text. Validation reuses the same parsers as the global
hotkey listener so an accepted capture is guaranteed to be bindable.
"""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QPushButton

from .hotkeys import format_shortcut, normalize_hold_key, parse_shortcut

_MODIFIER_KEYS = {
    Qt.Key.Key_Control: "ctrl",
    Qt.Key.Key_Alt: "alt",
    Qt.Key.Key_Shift: "shift",
    Qt.Key.Key_Meta: "cmd",
}
_MODIFIER_FLAGS = (
    (Qt.KeyboardModifier.ControlModifier, "ctrl"),
    (Qt.KeyboardModifier.AltModifier, "alt"),
    (Qt.KeyboardModifier.ShiftModifier, "shift"),
    (Qt.KeyboardModifier.MetaModifier, "cmd"),
)
_NAMED = {
    Qt.Key.Key_Space: "space",
    Qt.Key.Key_Return: "enter",
    Qt.Key.Key_Enter: "enter",
    Qt.Key.Key_Tab: "tab",
    Qt.Key.Key_Escape: "esc",
    Qt.Key.Key_CapsLock: "caps_lock",
}
for _n in range(1, 25):
    _NAMED[getattr(Qt.Key, f"Key_F{_n}")] = f"f{_n}"


class ShortcutCaptureButton(QPushButton):
    """A push button that captures a shortcut while it is recording."""

    captured = Signal(str)
    capture_error = Signal(str)
    capture_state_changed = Signal(bool)

    def __init__(self, mode: str, spec: str = "", parent=None):
        if mode not in ("toggle", "hold"):
            raise ValueError("mode must be toggle or hold")
        super().__init__(parent)
        self._mode = mode
        self._spec = ""
        self._recording = False
        self.setObjectName("secondaryButton")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumWidth(230)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.clicked.connect(self._on_clicked)
        self.set_spec(spec)

    # -- public API ------------------------------------------------------
    def value(self) -> str:
        return self._spec

    def set_spec(self, spec: str) -> None:
        self._spec = self._normalise(spec) or spec.strip().lower()
        self._refresh_text()

    def begin_capture(self) -> None:
        if self._recording:
            return
        self._recording = True
        self.setFocus(Qt.FocusReason.MouseFocusReason)
        try:
            self.grabKeyboard()
        except Exception:
            pass
        self._refresh_text()
        self.capture_state_changed.emit(True)

    def cancel_capture(self) -> None:
        if self._recording:
            self._stop(False)

    # -- internals -------------------------------------------------------
    def _normalise(self, spec: str) -> str:
        try:
            if self._mode == "hold":
                return normalize_hold_key(spec)
            return "+".join(parse_shortcut(spec))
        except ValueError:
            return ""

    def _display(self) -> str:
        if self._mode == "hold":
            try:
                return format_shortcut((normalize_hold_key(self._spec),))
            except ValueError:
                return "点击录入长按键"
        try:
            return format_shortcut(parse_shortcut(self._spec))
        except ValueError:
            return "点击录入快捷键"

    def _refresh_text(self) -> None:
        if self._recording:
            self.setText("请按下按键…（Esc 取消）")
        else:
            self.setText(self._display())
        if self._mode == "hold":
            self.setToolTip("点击后按下 F1–F24、Ctrl/Alt/Shift/Win，或 Caps Lock；Esc 取消")
        else:
            self.setToolTip("点击后直接按下组合键（例如 Ctrl+Alt+Space）；Esc 取消")

    def _on_clicked(self) -> None:
        if self._recording:
            self.cancel_capture()
        else:
            self.begin_capture()

    def _modifier_for_key(self, key: int) -> str | None:
        return _MODIFIER_KEYS.get(key)

    def _key_token(self, key: int) -> str | None:
        if key in _NAMED:
            return _NAMED[key]
        if Qt.Key.Key_A <= key <= Qt.Key.Key_Z:
            return chr(key).lower()
        if Qt.Key.Key_0 <= key <= Qt.Key.Key_9:
            return chr(key)
        return None

    def _modifiers(self, flags) -> list[str]:
        out = []
        for flag, token in _MODIFIER_FLAGS:
            if flags & flag:
                out.append(token)
        return out

    def keyPressEvent(self, event) -> None:  # noqa: N802 - Qt API
        if not self._recording:
            super().keyPressEvent(event)
            return
        if event.isAutoRepeat():
            return
        key = int(event.key())
        mods = event.modifiers()
        mod_token = self._modifier_for_key(key)
        # Esc alone cancels; Esc with modifiers can still be captured.
        if key == Qt.Key.Key_Escape and not self._modifiers(mods):
            self.cancel_capture()
            return
        if self._mode == "hold":
            token = mod_token or self._key_token(key)
            if token is None:
                self.capture_error.emit("长按键请使用 F1-F24、Ctrl/Alt/Shift/Win 或 Caps Lock")
                return
            try:
                spec = normalize_hold_key(token)
            except ValueError as exc:
                self.capture_error.emit(str(exc))
                return
            self._stop(True, spec)
            return
        # Toggle mode needs one ordinary key after optional modifiers.
        if mod_token is not None:
            partial = self._modifiers(mods)
            if partial:
                self.setText(format_shortcut(tuple(partial)) + " + …")
            return
        token = self._key_token(key)
        if token is None or token == "caps_lock":
            self.capture_error.emit("不支持这个按键；可用字母、数字、Space、Tab、Enter 或 F1-F24")
            return
        raw = "+".join(self._modifiers(mods) + [token])
        try:
            tokens = parse_shortcut(raw)
        except ValueError as exc:
            self.capture_error.emit(str(exc))
            return
        self._stop(True, "+".join(tokens))

    def _stop(self, accepted: bool, spec: str | None = None) -> None:
        if not self._recording:
            return
        self._recording = False
        try:
            self.releaseKeyboard()
        except Exception:
            pass
        if accepted and spec is not None:
            self._spec = spec
        self._refresh_text()
        self.capture_state_changed.emit(False)
        if accepted and spec is not None:
            self.captured.emit(spec)

    def focusOutEvent(self, event) -> None:  # noqa: N802 - Qt API
        if self._recording:
            self.cancel_capture()
        super().focusOutEvent(event)
