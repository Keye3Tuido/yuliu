import pytest

from yuliu.hotkeys import HotkeyManager, format_shortcut, parse_shortcut


def test_shortcut_parser_and_canonical_form():
    assert parse_shortcut("Control + Alt + Space") == ("ctrl", "alt", "space")
    assert parse_shortcut("shift+ctrl+f9") == ("ctrl", "shift", "f9")
    assert parse_shortcut("win+shift+a") == ("shift", "cmd", "a")
    with pytest.raises(ValueError):
        parse_shortcut("ctrl+alt")
    with pytest.raises(ValueError):
        parse_shortcut("ctrl+alt+a+b")
    with pytest.raises(ValueError):
        parse_shortcut("ctrl+alt+notakey")


def test_toggle_fires_once_until_combo_is_released():
    mgr = HotkeyManager("ctrl+alt+space", "f8", True)
    toggles=[]; holds=[]; user=[]
    mgr.toggle.connect(lambda: toggles.append(1))
    mgr.hold_started.connect(lambda: holds.append("start"))
    mgr.hold_released.connect(lambda: holds.append("end"))
    mgr.user_activity.connect(lambda: user.append(1))
    mgr._handle_press("ctrl"); mgr._handle_press("alt"); mgr._handle_press("space")
    mgr._handle_press("space")  # auto-repeat
    assert toggles == [1] and holds == [] and user == []
    mgr._handle_release("space"); mgr._handle_press("space")
    assert toggles == [1, 1]


def test_hold_key_and_user_activity_while_active():
    mgr = HotkeyManager("ctrl+alt+space", "f8", True)
    events=[]; errors=[]
    mgr.hold_started.connect(lambda: events.append("hold_start"))
    mgr.hold_released.connect(lambda: events.append("hold_end"))
    mgr.user_activity.connect(lambda: events.append("user"))
    mgr._handle_press("f8"); mgr._handle_press("f8")
    assert events == ["hold_start"]
    mgr.set_session_active(True)
    mgr._handle_press("a")
    assert events == ["hold_start", "user"]
    mgr._handle_release("f8")
    assert events == ["hold_start", "user", "hold_end"]


def test_modifier_prefix_for_stop_hotkey_is_not_user_activity():
    mgr = HotkeyManager("ctrl+alt+space", "f8", True)
    user=[]; toggles=[]
    mgr.user_activity.connect(lambda: user.append(1))
    mgr.toggle.connect(lambda: toggles.append(1))
    mgr.set_session_active(True)
    mgr._handle_press("ctrl"); mgr._handle_press("alt"); mgr._handle_press("space")
    assert toggles == [1] and user == []


def test_injected_events_are_suppressed():
    mgr = HotkeyManager("ctrl+alt+space", "f8", True)
    toggles=[]; user=[]
    mgr.toggle.connect(lambda: toggles.append(1)); mgr.user_activity.connect(lambda: user.append(1))
    mgr.begin_injection()
    mgr._handle_press("ctrl"); mgr._handle_press("alt"); mgr._handle_press("space")
    mgr.end_injection()
    assert toggles == [] and user == []


def test_pynput_injected_flag_blocks_synthetic_events_and_keeps_real_combo_during_window():
    from types import SimpleNamespace

    def key(name):
        return SimpleNamespace(name=name)

    mgr = HotkeyManager("ctrl+alt+space", "f8", True)
    toggles = []
    mgr.toggle.connect(lambda: toggles.append(1))
    for name in ("ctrl", "alt", "space"):
        mgr._on_press(key(name), True)
    assert toggles == [] and mgr._pressed == set()
    # Real events arriving inside the 160 ms fallback window must still work.
    mgr.begin_injection(); mgr.end_injection()
    for name in ("ctrl", "alt", "space"):
        mgr._on_press(key(name), False)
    assert toggles == [1]
    for name in ("space", "alt", "ctrl"):
        mgr._on_release(key(name), False)


def test_click_activity_is_not_dropped_during_injection():
    mgr = HotkeyManager("ctrl+alt+space", "f8", True)
    activity = []
    mgr.user_activity.connect(lambda: activity.append(1))
    mgr.set_session_active(True)
    mgr.begin_injection()
    mgr._on_click(0, 0, None, True)
    assert activity == [1]


def test_capture_mode_ignores_global_hotkeys_and_resets_pressed_state():
    mgr = HotkeyManager("ctrl+alt+space", "f8", True)
    toggles=[]
    mgr.toggle.connect(lambda: toggles.append(1))
    mgr._handle_press("ctrl")
    mgr.set_capture_mode(True)
    mgr._handle_press("alt"); mgr._handle_press("space")
    assert toggles == []
    mgr.set_capture_mode(False)
    mgr._handle_press("ctrl"); mgr._handle_press("alt"); mgr._handle_press("space")
    assert toggles == [1]
