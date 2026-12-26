"""Global toggle and hold-to-talk bindings (AppKit on macOS, pynput elsewhere)."""
from __future__ import annotations

import sys
import time
import re
import logging
from typing import Iterable

from PySide6.QtCore import QObject, Signal

logger = logging.getLogger("yuliu")

MODIFIER_TOKENS = {"ctrl", "alt", "shift", "cmd"}
_ALIASES = {
    "control": "ctrl",
    "ctl": "ctrl",
    "option": "alt",
    "opt": "alt",
    "command": "cmd",
    "super": "cmd",
    "win": "cmd",
    "windows": "cmd",
    "return": "enter",
    "escape": "esc",
    "spacebar": "space",
}
_MOD_ORDER = ("ctrl", "alt", "shift", "cmd")


def _clean_token(token: str) -> str:
    token = token.strip().lower()
    return _ALIASES.get(token, token)


def parse_shortcut(spec: str) -> tuple[str, ...]:
    """Validate and canonicalise 'ctrl+alt+space' style shortcuts.

    Raises ValueError with a user-readable reason.
    """
    raw = [_clean_token(p) for p in spec.replace(" ", "").split("+") if p != ""]
    if not raw:
        raise ValueError("快捷键不能为空")
    mods: list[str] = []
    key = ""
    for token in raw:
        if token in MODIFIER_TOKENS:
            if token not in mods:
                mods.append(token)
        else:
            if key:
                raise ValueError("快捷键只能包含一个非修饰键")
            key = token
    if not key:
        raise ValueError("快捷键还需要一个普通按键（例如 Space 或 F9）")
    if not (len(key) == 1 or key in {"space", "enter", "tab", "esc"} or
            (key.startswith("f") and key[1:].isdigit() and 1 <= int(key[1:]) <= 24)):
        raise ValueError("不支持这个按键；可用字母、数字、Space、Tab、Esc 或 F1-F24")
    ordered = [m for m in _MOD_ORDER if m in mods] + [key]
    if len(ordered) == 1 and key in MODIFIER_TOKENS:
        raise ValueError("普通按键不能是单独的修饰键")
    return tuple(ordered)


def format_shortcut(tokens: Iterable[str]) -> str:
    names = {
        "ctrl": "⌃" if sys.platform == "darwin" else "Ctrl",
        "alt": "⌥" if sys.platform == "darwin" else "Alt",
        "shift": "⇧" if sys.platform == "darwin" else "Shift",
        "cmd": "⌘" if sys.platform == "darwin" else "Win",
        "space": "Space",
        "enter": "Enter",
        "tab": "Tab",
        "esc": "Esc",
    }
    out = []
    for t in tokens:
        label = names.get(t, t.upper() if t.startswith("f") else t.upper())
        out.append(label)
    sep = " " if sys.platform == "darwin" else " + "
    return sep.join(out)


def normalize_hold_key(value: str) -> str:
    """Hold-to-talk keys must not be normal typing characters."""
    token = _clean_token(value)
    if token in MODIFIER_TOKENS or token in {"caps_lock"}:
        return token
    if re.fullmatch(r"f(?:[1-9]|1[0-9]|2[0-4])", token):
        return token
    raise ValueError("长按键请使用 F1-F24 或 Ctrl/Alt/Shift/⌘；字母或空格会干扰正常输入")


def describe_hold(token: str) -> str:
    return format_shortcut((token,))


def _key_token(key: object) -> str | None:
    """Normalise a pynput key event to a small, layout-stable token."""
    try:
        name = getattr(key, "name", None)
        if name:
            name = str(name).lower()
            if name in {"ctrl_l", "ctrl_r"}:
                return "ctrl"
            if name in {"alt_l", "alt_r", "alt_gr"}:
                return "alt"
            if name in {"shift_l", "shift_r"}:
                return "shift"
            if name in {"cmd_l", "cmd_r", "cmd"}:
                return "cmd"
            if name in {"space", "enter", "tab", "esc"}:
                return name
            if name.startswith("f") and name[1:].isdigit():
                return name
            # Other named keys are valid hold candidates but not toggle keys.
            return name
        char = getattr(key, "char", None)
        if isinstance(char, str) and char:
            if char == " ":
                return "space"
            return char.lower()
    except Exception:
        return None
    return None


class HotkeyManager(QObject):
    toggle = Signal()
    hold_started = Signal()
    hold_released = Signal()
    user_activity = Signal()
    error = Signal(str)

    def __init__(self, toggle_spec: str = "ctrl+alt+space", hold_key: str = "f8",
                 hold_enabled: bool = True):
        super().__init__()
        try:
            self._toggle: tuple[str, ...] = parse_shortcut(toggle_spec)
        except ValueError:
            self._toggle = ("cmd", "alt", "space") if sys.platform == "darwin" else ("ctrl", "alt", "space")
        try:
            self._hold = normalize_hold_key(hold_key)
        except ValueError:
            self._hold = "f8"
        self._hold_enabled = bool(hold_enabled)
        self._pressed: set[str] = set()
        self._toggle_latched = False
        self._hold_down = False
        self._capture_mode = False
        self._injecting = 0
        self._suppress_after = 0.0
        self._session_active = False
        self._keyboard_listener = None
        self._mouse_listener = None
        self._running = False
        self._native_hotkeys = None
        self._native_hotkeys_active = False
        self._native_hold_down = False

    def update_bindings(self, toggle_spec: str, hold_key: str, hold_enabled: bool) -> None:
        parsed = parse_shortcut(toggle_spec)
        hold = normalize_hold_key(hold_key)
        self._toggle = parsed
        self._hold = hold
        self._hold_enabled = bool(hold_enabled)
        self._pressed.clear()
        self._toggle_latched = False
        self._hold_down = False
        self._native_hold_down = False
        if self._running and sys.platform == "win32" and not self._capture_mode:
            self._stop_native_hotkeys()
            error = self._start_native_hotkeys()
            if error:
                self.error.emit(error)

    def set_capture_mode(self, active: bool) -> None:
        """Ignore global hotkeys while the user is recording a new shortcut."""
        self._capture_mode = bool(active)
        self._pressed.clear()
        self._toggle_latched = False
        self._hold_down = False
        self._native_hold_down = False
        if self._running and sys.platform == "win32":
            if self._capture_mode:
                # The settings window captures real keys through Qt. A global
                # RegisterHotKey registration would consume them before Qt sees
                # them, so pause the native registration while recording.
                self._stop_native_hotkeys()
            elif not self._native_hotkeys_active:
                error = self._start_native_hotkeys()
                if error:
                    self.error.emit(error)

    def set_session_active(self, active: bool) -> None:
        self._session_active = bool(active)

    def begin_injection(self) -> None:
        self._injecting += 1

    def end_injection(self) -> None:
        self._injecting = max(0, self._injecting - 1)
        self._suppress_after = time.monotonic() + 0.16

    def _suppressed(self) -> bool:
        return self._injecting > 0 or time.monotonic() < self._suppress_after

    def _handle_press(self, token: str | None, *, injected: bool | None = None) -> None:
        # On Windows pynput 1.8+ supplies an injected flag with every callback.
        # Trust it when present: do not let the legacy 160 ms time window swallow
        # real stop keys or clicks. The time window remains only as a fallback
        # for platforms/older pynput builds that do not report the flag.
        if token is None or self._capture_mode:
            return
        if injected is True:
            return
        if injected is None and self._suppressed():
            return
        if token in self._pressed:
            return
        self._pressed.add(token)
        combo_ready = set(self._toggle).issubset(self._pressed)
        if combo_ready and not self._toggle_latched:
            self._toggle_latched = True
            if not self._native_hotkeys_active:
                self.toggle.emit()
            return
        if self._hold_enabled and token == self._hold:
            if not self._hold_down:
                self._hold_down = True
                if not self._native_hotkeys_active:
                    self.hold_started.emit()
            return
        # Modifier prefixes may belong to the stop shortcut; wait for a real key.
        if token in MODIFIER_TOKENS or token in {"caps_lock", "num_lock", "scroll_lock"}:
            return
        if self._session_active:
            self.user_activity.emit()

    def _handle_release(self, token: str | None, *, injected: bool | None = None) -> None:
        if token is None or self._capture_mode or injected is True:
            return
        self._pressed.discard(token)
        if not set(self._toggle).issubset(self._pressed):
            self._toggle_latched = False
        if self._hold_down and token == self._hold:
            self._hold_down = False
            if self._native_hotkeys_active:
                native = self._native_hotkeys
                if native is not None:
                    native.release_early("hold")
            else:
                self.hold_released.emit()

    def _on_press(self, key: object, injected: bool | None = None) -> None:
        try:
            self._handle_press(_key_token(key), injected=injected)
        except Exception as exc:
            self.error.emit(f"快捷键处理失败：{type(exc).__name__}")

    def _on_release(self, key: object, injected: bool | None = None) -> None:
        try:
            self._handle_release(_key_token(key), injected=injected)
        except Exception as exc:
            self.error.emit(f"快捷键处理失败：{type(exc).__name__}")

    def _on_click(self, _x: int, _y: int, _button: object, pressed: bool) -> None:
        # The app never synthesizes mouse input, so a real click must always count
        # as user activity even during the keyboard-injection fallback window.
        if pressed and self._session_active:
            self.user_activity.emit()

    # -- Windows native hotkeys ------------------------------------------
    def _on_native_toggle(self) -> None:
        if self._native_hotkeys_active and not self._capture_mode:
            self.toggle.emit()

    def _on_native_hold_start(self) -> None:
        if not self._native_hotkeys_active or self._capture_mode:
            return
        if not self._native_hold_down:
            self._native_hold_down = True
            self.hold_started.emit()

    def _on_native_hold_release(self) -> None:
        if not self._native_hold_down:
            return
        self._native_hold_down = False
        self.hold_released.emit()

    def _start_native_hotkeys(self) -> str:
        """Register Windows system hotkeys; return an error text on fallback."""
        self._native_hotkeys_active = False
        self._native_hold_down = False
        try:
            from .system.windows_hotkeys import WindowsHotkeyListener
            native = WindowsHotkeyListener(
                self._toggle,
                (self._hold,) if self._hold_enabled else None,
                on_toggle=self._on_native_toggle,
                on_hold_start=self._on_native_hold_start,
                on_hold_release=self._on_native_hold_release,
            )
        except Exception as exc:
            logger.warning("windows_hotkeys_unavailable type=%s", type(exc).__name__)
            return "Windows 全局快捷键不可用，已回退到键盘监听。"
        if native.start():
            self._native_hotkeys = native
            self._native_hotkeys_active = True
            return ""
        error = native.last_error or "Windows 全局快捷键启动失败。"
        logger.warning("windows_hotkeys_start_failed reason=%s", error)
        self._native_hotkeys = None
        return error + "已回退到键盘监听；在管理员窗口前可能无法响应。"

    def _stop_native_hotkeys(self) -> None:
        self._native_hotkeys_active = False
        self._native_hold_down = False
        native = self._native_hotkeys
        self._native_hotkeys = None
        if native is not None:
            try:
                native.stop()
            except Exception:
                pass

    def start(self) -> bool:
        if self._running:
            return True
        self._running = True
        native_error = ""
        if sys.platform == "win32":
            native_error = self._start_native_hotkeys()
        if sys.platform == "darwin":
            # pynput initializes Carbon input sources on a worker, which traps
            # rather than raising a Python exception on recent macOS releases.
            try:
                from .system.macos import MacHotkeys
                listener = MacHotkeys(self._handle_press, self._handle_release, self._on_click, self.error.emit)
                listener.start()
                self._keyboard_listener = listener
                self._running = True
            except Exception as exc:
                self.error.emit(f"无法启动 macOS 全局快捷键：{exc}")
                self._running = False
            return self._running
        try:
            from pynput import keyboard, mouse
        except Exception as exc:
            if self._native_hotkeys_active:
                logger.warning("pynput_unavailable type=%s", type(exc).__name__)
                return True
            self.error.emit(f"无法加载全局键盘监听：{exc}")
            self._running = False
            return False
        try:
            self._keyboard_listener = keyboard.Listener(on_press=self._on_press, on_release=self._on_release)
            self._keyboard_listener.daemon = True
            self._keyboard_listener.start()
            self._mouse_listener = mouse.Listener(on_click=self._on_click)
            self._mouse_listener.daemon = True
            self._mouse_listener.start()
        except Exception as exc:
            if self._native_hotkeys_active:
                logger.warning("pynput_listener_unavailable type=%s", type(exc).__name__)
                self._stop_pynput_listeners()
                return True
            self.error.emit(f"无法启动全局快捷键：{type(exc).__name__}")
            self.stop()
            return False
        if native_error:
            self.error.emit(native_error)
        return True

    def stop(self) -> None:
        self._running = False
        self._stop_native_hotkeys()
        self._stop_pynput_listeners()
        self._pressed.clear()
        self._hold_down = self._toggle_latched = False
        self._native_hold_down = False

    def _stop_pynput_listeners(self) -> None:
        for listener in (self._keyboard_listener, self._mouse_listener):
            try:
                if listener is not None:
                    listener.stop()
            except Exception:
                pass
        self._keyboard_listener = None
        self._mouse_listener = None
