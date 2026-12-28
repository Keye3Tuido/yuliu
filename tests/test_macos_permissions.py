import sys
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from yuliu.app import YuliuApp
from yuliu.hotkeys import HotkeyManager


def test_mac_request_only_uses_system_prompt(monkeypatch):
    from yuliu.system.macos import MacInput

    backend = MacInput()
    monkeypatch.setattr(backend, "_load", lambda: True)
    backend._as = Mock(kAXTrustedCheckOptionPrompt="prompt")
    backend._as.AXIsProcessTrustedWithOptions.return_value = False
    opened = Mock()
    monkeypatch.setattr("subprocess.Popen", opened)
    backend.prompt_permissions()
    backend._as.AXIsProcessTrustedWithOptions.assert_called_once_with({"prompt": True})
    opened.assert_not_called()


def test_recheck_and_return_from_settings_are_silent(monkeypatch):
    from PySide6.QtCore import Qt

    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    app = Mock(_hotkeys_started=False, _hotkeys_disabled=False, _quitting=False)
    app._perm_timer.isActive.return_value = False
    app._refresh_permissions = lambda: YuliuApp._refresh_permissions(app)
    app._input.permissions_ok.return_value = False, "missing"
    YuliuApp._on_permissions_check(app)
    app._input.prompt_permissions.assert_not_called()
    app._input.renew_accessibility.assert_not_called()
    YuliuApp._on_permissions_requested(app)
    app._input.renew_accessibility.assert_called_once()
    app._input.prompt_permissions.assert_not_called()
    app._perm_timer.isActive.return_value = True
    YuliuApp._on_permissions_requested(app)
    app._input.renew_accessibility.assert_called_once()
    app._perm_timer.start.assert_called_once()
    app._perm_polls = 59
    YuliuApp._poll_permissions(app)
    app._perm_timer.stop.assert_called_once()
    app._input.permissions_ok.return_value = True, ""
    app._hotkeys.start.return_value = True
    YuliuApp._on_app_state_changed(app, Qt.ApplicationState.ApplicationActive)
    YuliuApp._on_permissions_check(app)
    YuliuApp._on_permissions_requested(app)
    app._hotkeys.start.assert_called_once()
    app._input.renew_accessibility.assert_called_once()
    app._input.prompt_permissions.assert_not_called()
    assert app.window.set_permission_status.call_args.args[0] is True


def test_authorize_falls_back_to_system_prompt_when_record_reset_is_rejected(monkeypatch):
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    app = Mock(_hotkeys_started=False, _hotkeys_disabled=False)
    app._perm_timer.isActive.return_value = False
    app._refresh_permissions = lambda: YuliuApp._refresh_permissions(app)
    app._input.permissions_ok.return_value = (False, "missing")
    app._input.renew_accessibility.side_effect = RuntimeError("reset rejected")
    YuliuApp._on_permissions_requested(app)
    app._input.renew_accessibility.assert_called_once()
    app._input.prompt_permissions.assert_called_once()
    app._perm_timer.start.assert_called_once()


def test_trusted_listener_error_never_requests_access(monkeypatch):
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    app = Mock(_hotkeys_started=False, _hotkeys_disabled=False)
    app._refresh_permissions = lambda: YuliuApp._refresh_permissions(app)
    app._input.permissions_ok.return_value = True, ""
    app._hotkeys.start.return_value = False
    YuliuApp._on_permissions_requested(app)
    app._input.permissions_ok.assert_called_once()
    app._input.prompt_permissions.assert_not_called()
    app._input.renew_accessibility.assert_not_called()
    assert not app.window.set_permission_status.call_args.kwargs["can_request"]


def test_source_gui_never_prompts_or_uses_terminal_trust(monkeypatch):
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.delattr(sys, "frozen", raising=False)
    app = Mock(_hotkeys_started=False, _hotkeys_disabled=False)
    assert not YuliuApp._refresh_permissions(app)
    YuliuApp._on_permissions_requested(app)
    app._input.prompt_permissions.assert_not_called()
    app._input.renew_accessibility.assert_not_called()
    app._hotkeys.start.assert_not_called()
    assert "Yuliu.command" in app.window.show_notice.call_args.args[0]


def test_grant_retries_listener_failure_and_releases_on_revocation(monkeypatch):
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    app = Mock(_hotkeys_started=False, _hotkeys_disabled=False)
    app._input.permissions_ok.side_effect = [(False, "missing"), (True, ""), (True, ""), (True, ""), (False, "missing")]
    app._hotkeys.start.side_effect = [False, True]
    check = YuliuApp._refresh_permissions
    assert not check(app)
    app._hotkeys.start.assert_not_called()
    assert not check(app) and not app._hotkeys_started
    assert check(app) and check(app)
    assert app._hotkeys.start.call_count == 2
    assert not check(app)
    app._hotkeys.stop.assert_called_once()


@pytest.mark.skipif(sys.platform != "darwin", reason="macOS AppKit")
def test_mac_shortcuts_without_background_carbon_or_system_input(monkeypatch):
    import AppKit as ns

    # Capture the actual handler without installing a system-wide monitor.
    events = []
    removed = []
    monitor = object()
    def register(mask, handler):
        events.append(handler)
        return monitor
    fake = SimpleNamespace(addGlobalMonitorForEventsMatchingMask_handler_=register,
                           removeMonitor_=removed.append)
    monkeypatch.setitem(sys.modules, "AppKit", SimpleNamespace(NSEvent=fake, **{
        name: getattr(ns, name) for name in dir(ns) if name.startswith(("NSEventMask", "NSEventModifierFlag", "NSEventType"))
    }))
    mgr = HotkeyManager("cmd+shift+space", "f8", True)
    actions = []
    mgr.toggle.connect(lambda: actions.append("toggle"))
    mgr.hold_started.connect(lambda: actions.append("start"))
    mgr.hold_released.connect(lambda: actions.append("stop"))
    mgr.user_activity.connect(lambda: actions.append("click"))
    assert mgr.start() and mgr.start() and len(events) == 1
    def send(kind, key=0, text="", flags=0):
        events[0](SimpleNamespace(type=lambda: kind, keyCode=lambda: key, CGEvent=lambda: None,
                                  modifierFlags=lambda: flags, charactersIgnoringModifiers=lambda: text))
    combo = ns.NSEventModifierFlagCommand | ns.NSEventModifierFlagShift
    send(ns.NSEventTypeFlagsChanged, flags=combo)
    send(ns.NSEventTypeKeyDown, 49, " ", combo)
    send(ns.NSEventTypeKeyDown, 49, " ", combo)
    send(ns.NSEventTypeKeyUp, 49, " ", combo)
    send(ns.NSEventTypeFlagsChanged)
    send(ns.NSEventTypeKeyDown, 100, chr(0xF70B))
    send(ns.NSEventTypeKeyUp, 100, chr(0xF70B))
    mgr.set_session_active(True)
    send(ns.NSEventTypeLeftMouseDown)
    mgr.stop(); mgr.stop()
    assert actions == ["toggle", "start", "stop", "click"]
    assert removed == [monitor]
