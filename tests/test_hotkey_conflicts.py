import ctypes
import sys

import pytest

from yuliu.hotkey_conflicts import find_hotkey_conflict


def test_default_and_overlapping_shortcuts_are_detected():
    assert find_hotkey_conflict("ctrl+alt+space", "f8", probe_os_registration=False) is None
    assert "相同" in find_hotkey_conflict("f8", "f8", probe_os_registration=False)
    assert "修饰键" in find_hotkey_conflict("ctrl+alt+space", "alt", probe_os_registration=False)
    assert "重叠" in find_hotkey_conflict("ctrl+f8", "f8", probe_os_registration=False)
    assert find_hotkey_conflict("ctrl+alt+space", "alt", hold_enabled=False,
                                probe_os_registration=False) is None
    assert "正常键盘" in find_hotkey_conflict("a", "f8", probe_os_registration=False)
    reserved = "alt+tab" if sys.platform == "win32" else "cmd+tab"
    assert "系统保留" in find_hotkey_conflict(reserved, "f8", probe_os_registration=False)


def test_macos_default_avoids_finder_search_shortcut(monkeypatch):
    monkeypatch.setattr(sys, "platform", "darwin")
    assert find_hotkey_conflict("cmd+alt+space", "f8", probe_os_registration=False)
    assert find_hotkey_conflict("cmd+shift+space", "f8", probe_os_registration=False) is None


@pytest.mark.skipif(sys.platform != "win32", reason="uses Windows RegisterHotKey")
def test_windows_registered_hotkey_is_reported_as_conflict():
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    hotkey_id = 0x7A12
    modifiers = 0x0001 | 0x0002 | 0x0004  # Alt + Ctrl + Shift
    vk_f12 = 0x7B
    registered = bool(user32.RegisterHotKey(None, hotkey_id, modifiers, vk_f12))
    if not registered:
        pytest.skip("test hotkey already registered on this desktop")
    try:
        # Isolate the registered toggle combination from any hold key that a
        # concurrently running Yuliu instance (or another app) may hold.
        message = find_hotkey_conflict("ctrl+alt+shift+f12", "f8", hold_enabled=False)
        assert message and "注册" in message
    finally:
        user32.UnregisterHotKey(None, hotkey_id)
    assert find_hotkey_conflict("ctrl+alt+shift+f12", "f8", hold_enabled=False) is None
