from yuliu.hotkeys import HotkeyManager
from yuliu.system.windows_hotkeys import (
    MOD_ALT,
    MOD_CONTROL,
    MOD_NOREPEAT,
    HoldReleaseTracker,
    _build_bindings,
    keyboard_repeat_timing,
    token_vk,
)


def test_windows_hotkey_bindings_use_native_modifiers_and_hold_heartbeat():
    toggle, hold = _build_bindings(("ctrl", "alt", "space"), ("f8",))
    assert toggle.kind == "toggle"
    assert toggle.modifiers == MOD_CONTROL | MOD_ALT | MOD_NOREPEAT
    assert toggle.vk == 0x20
    # Hold must not use MOD_NOREPEAT: repeated WM_HOTKEY messages are the
    # fallback release heartbeat when GetAsyncKeyState is blocked by UIPI.
    assert hold.kind == "hold"
    assert hold.modifiers == 0
    assert hold.vk == token_vk("f8") == 0x77
    assert token_vk("a") == ord("A")
    assert token_vk("f24") == 0x87


def test_windows_keyboard_repeat_settings_map_to_safe_seconds():
    assert keyboard_repeat_timing(0, 31) == (0.25, 1.0 / 30.0)
    assert keyboard_repeat_timing(3, 0) == (1.0, 0.4)
    assert keyboard_repeat_timing(99, 99) == (1.0, 1.0 / 30.0)


def test_hold_release_tracker_uses_key_state_when_visible():
    tracker = HoldReleaseTracker(delay_s=0.5, period_s=0.04, margin_s=0.18, cooldown_s=0.06)
    assert tracker.press(10.0, True)
    assert not tracker.poll(10.2, True)
    assert not tracker.poll(10.6, True)  # auto-repeat disabled: still held
    assert tracker.poll(10.7, False)
    assert not tracker.poll(10.71, False)
    assert not tracker.press(10.73, True)  # ignore a stale repeat
    assert tracker.press(10.77, True)


def test_hold_release_tracker_falls_back_to_repeat_heartbeat():
    tracker = HoldReleaseTracker(delay_s=0.5, period_s=0.04, margin_s=0.18, cooldown_s=0.06)
    assert tracker.press(10.0, False)  # UIPI hides GetAsyncKeyState
    assert not tracker.poll(10.5, False)
    assert not tracker.poll(10.7, False)
    assert not tracker.press(10.72, False)  # keyboard auto-repeat
    assert not tracker.poll(10.8, False)
    assert tracker.poll(10.95, False)
    assert not tracker.press(10.96, False)  # stale repeat after release
    assert tracker.press(11.03, False)


def test_hold_release_tracker_fast_hook_release_ignores_late_repeat():
    tracker = HoldReleaseTracker(delay_s=0.5, period_s=0.04, margin_s=0.18, cooldown_s=0.06)
    assert tracker.press(10.0, True)
    assert tracker.release_early(10.1)
    assert not tracker.release_early(10.11)
    assert not tracker.press(10.12, False)
    assert tracker.press(10.17, True)


def test_hook_does_not_duplicate_actions_when_native_hotkeys_are_active():
    class NativeStub:
        def __init__(self):
            self.released = []

        def release_early(self, kind="hold"):
            self.released.append(kind)

    manager = HotkeyManager("ctrl+alt+space", "f8", True)
    native = NativeStub()
    manager._native_hotkeys = native
    manager._native_hotkeys_active = True
    events = []
    manager.toggle.connect(lambda: events.append("toggle"))
    manager.hold_started.connect(lambda: events.append("hold_start"))
    manager.hold_released.connect(lambda: events.append("hold_release"))
    for token in ("ctrl", "alt", "space"):
        manager._handle_press(token)
    assert events == []
    manager._on_native_toggle()
    assert events == ["toggle"]
    for token in ("space", "alt", "ctrl"):
        manager._handle_release(token)
    manager._handle_press("f8")
    assert events == ["toggle"]  # native start callback is authoritative
    manager._on_native_hold_start()
    assert events == ["toggle", "hold_start"]
    manager._handle_release("f8")
    assert native.released == ["hold"]
    manager._on_native_hold_release()
    manager._on_native_hold_release()
    assert events == ["toggle", "hold_start", "hold_release"]
