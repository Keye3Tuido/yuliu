"""Detect shortcuts that would fight each other or the operating system.

Two layers:
  * deterministic rules (overlap between toggle and hold, risky unmodified typing keys,
    well-known OS shortcuts);
  * a short RegisterHotKey probe on Windows for shortcuts already registered by
    another application. It does not claim to see low-level keyboard hooks.
"""
from __future__ import annotations

import ctypes
import sys

from .hotkeys import format_shortcut, normalize_hold_key, parse_shortcut

_MODS = {"ctrl", "alt", "shift", "cmd"}

def _canonical(spec: str) -> str:
    return "+".join(parse_shortcut(spec))


# Well-known shortcuts the OS consumes before an ordinary key listener can use them.
_WINDOWS_RESERVED = {_canonical(s) for s in (
    "alt+tab", "alt+shift+tab", "alt+f4", "alt+esc", "ctrl+shift+esc",
    "cmd+d", "cmd+e", "cmd+l", "cmd+r", "cmd+tab", "cmd+s", "cmd+space",
)}
_MACOS_RESERVED = {_canonical(s) for s in (
    "cmd+space", "ctrl+space", "cmd+alt+space", "cmd+tab", "cmd+shift+tab",
    "cmd+shift+3", "cmd+shift+4", "cmd+shift+5", "cmd+q", "cmd+h", "cmd+m", "cmd+w",
)}


def _key_name(token: str) -> str:
    names = {"space": "Space", "tab": "Tab", "enter": "Enter", "esc": "Esc"}
    return names.get(token, token.upper())


def _pretty(tokens: tuple[str, ...]) -> str:
    return " + ".join(_MODS_LABEL.get(t, _key_name(t)) for t in tokens)


_MODS_LABEL = {"ctrl": "Ctrl", "alt": "Alt", "shift": "Shift", "cmd": "Win" if sys.platform == "win32" else "⌘"}


def _windows_vk(token: str) -> int | None:
    if len(token) == 1 and token.isascii() and token.isalnum():
        return ord(token.upper())
    names = {"space": 0x20, "enter": 0x0D, "tab": 0x09, "esc": 0x1B}
    if token in names:
        return names[token]
    if token.startswith("f") and token[1:].isdigit() and 1 <= int(token[1:]) <= 24:
        return 0x70 + int(token[1:]) - 1
    return None


def _windows_registration_conflict(tokens: tuple[str, ...]) -> str | None:
    """Return a message only when Windows explicitly reports the hotkey is taken."""
    try:
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        modifiers = 0
        if "alt" in tokens:
            modifiers |= 0x0001
        if "ctrl" in tokens:
            modifiers |= 0x0002
        if "shift" in tokens:
            modifiers |= 0x0004
        if "cmd" in tokens:
            modifiers |= 0x0008
        vk = _windows_vk(tokens[-1])
        if vk is None:
            return None
        hotkey_id = 0x594C  # arbitrary per-thread id; not global
        if user32.RegisterHotKey(None, hotkey_id, modifiers, vk):
            user32.UnregisterHotKey(None, hotkey_id)
            return None
        error = ctypes.get_last_error()
        if error == 1409:  # ERROR_HOTKEY_ALREADY_REGISTERED
            return f"{_pretty(tokens)} 已被其他程序注册为全局快捷键，请换一个组合。"
    except Exception:
        return None
    return None


def find_hotkey_conflict(toggle_spec: str, hold_key: str, *, hold_enabled: bool = True,
                         probe_os_registration: bool = True) -> str | None:
    """Return a user-readable conflict reason, or None.

    Raises ValueError when either binding is syntactically invalid.
    """
    toggle = parse_shortcut(toggle_spec)
    hold = normalize_hold_key(hold_key)
    pretty_toggle = _pretty(toggle)
    if hold_enabled and hold in toggle:
        if len(toggle) == 1:
            return f"切换快捷键 {pretty_toggle} 与长按键相同，两种触发会互相抢占。"
        if hold in _MODS:
            return (f"长按键 {_pretty((hold,))} 同时是切换快捷键 {pretty_toggle} 的修饰键，"
                    "按住说话时会干扰切换键；请换一个长按键或切换组合。")
        return (f"长按键 {_pretty((hold,))} 也在切换快捷键 {pretty_toggle} 中，"
                "按住时可能误触切换；请换成不重叠的组合。")
    # A printable key without a modifier would hijack normal typing.
    if len(toggle) == 1 and not (toggle[0].startswith("f") and toggle[0][1:].isdigit()):
        return f"切换快捷键 {pretty_toggle} 没有修饰键，会和正常键盘输入冲突；请加 Ctrl/Alt/Shift/Win 或改用 F 键。"
    canonical = "+".join(toggle)
    reserved = _WINDOWS_RESERVED if sys.platform == "win32" else _MACOS_RESERVED
    if canonical in reserved:
        return f"{pretty_toggle} 通常是系统保留快捷键，难以被语流可靠捕获；请换一个组合。"
    if sys.platform == "win32" and "cmd" in toggle:
        return "含 Win 键的组合通常由系统占用，建议改用 Ctrl / Alt / Shift 的组合或 F 键。"
    if probe_os_registration and sys.platform == "win32":
        conflict = _windows_registration_conflict(toggle)
        if conflict:
            return conflict
        if hold_enabled:
            conflict = _windows_registration_conflict((hold,))
            if conflict:
                return conflict
    return None
