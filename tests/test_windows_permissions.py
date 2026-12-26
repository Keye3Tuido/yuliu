import sys
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from yuliu.app import WINDOWS_ADMIN_ADVICE, YuliuApp
from yuliu.diagnostics import format_text
from yuliu.main_window import MainWindow


@pytest.mark.skipif(sys.platform != "win32", reason="Windows token elevation")
def test_windows_input_checks_current_process_elevation(monkeypatch):
    from yuliu.system import windows
    from yuliu.system.windows import WindowsInput

    monkeypatch.setattr(windows, "_current_token_is_elevated", lambda: False)
    assert WindowsInput().is_elevated() is False
    monkeypatch.setattr(windows, "_current_token_is_elevated", lambda: True)
    assert WindowsInput().is_elevated() is True

    def unavailable():
        raise OSError("token query failed")

    monkeypatch.setattr(windows, "_current_token_is_elevated", unavailable)
    assert WindowsInput().is_elevated() is False


def _permission_app(elevated):
    app = Mock(
        _hotkeys_started=False,
        _hotkeys_disabled=False,
        _admin_hint_shown=False,
        _windows_elevated=None,
    )
    app._input.permissions_ok.return_value = (True, "")
    app._input.is_elevated.return_value = elevated
    app._hotkeys.start.return_value = True
    return app


def test_windows_non_admin_gets_admin_suggestion_without_disabling_hotkeys(monkeypatch):
    monkeypatch.setattr(sys, "platform", "win32")
    app = _permission_app(False)
    assert YuliuApp._refresh_permissions(app)
    assert app._hotkeys.start.call_count == 1
    assert app._hotkeys_started is True
    assert app._windows_elevated is False
    assert app.window.set_permission_status.call_args.kwargs["suggestion"] == WINDOWS_ADMIN_ADVICE
    app.window.show_notice.assert_called_once_with(WINDOWS_ADMIN_ADVICE, "warn")
    # Subsequent refreshes keep the persistent hint but do not spam the notice.
    assert YuliuApp._refresh_permissions(app)
    assert app.window.show_notice.call_count == 1


def test_windows_admin_has_no_admin_suggestion(monkeypatch):
    monkeypatch.setattr(sys, "platform", "win32")
    app = _permission_app(True)
    assert YuliuApp._refresh_permissions(app)
    assert app._windows_elevated is True
    assert app.window.set_permission_status.call_args.kwargs["suggestion"] == ""
    app.window.show_notice.assert_not_called()


def test_windows_elevation_probe_failure_is_conservative(monkeypatch):
    monkeypatch.setattr(sys, "platform", "win32")
    app = _permission_app(False)
    app._input.is_elevated.side_effect = OSError("token query failed")
    assert YuliuApp._refresh_permissions(app)
    assert app.window.set_permission_status.call_args.kwargs["suggestion"] == WINDOWS_ADMIN_ADVICE


class _WidgetStub:
    def __init__(self):
        self.text = None
        self.visible = None

    def setText(self, text):
        self.text = text

    def show(self):
        self.visible = True

    def hide(self):
        self.visible = False


def test_permission_status_persistently_shows_admin_suggestion():
    window = SimpleNamespace(
        perm_summary=_WidgetStub(),
        perm_button=_WidgetStub(),
        home_perm_hint=_WidgetStub(),
    )
    MainWindow.set_permission_status(
        window, True, "", can_request=False, suggestion=WINDOWS_ADMIN_ADVICE
    )
    assert window.perm_summary.text == WINDOWS_ADMIN_ADVICE
    assert window.home_perm_hint.text == WINDOWS_ADMIN_ADVICE
    assert window.home_perm_hint.visible is True
    assert window.perm_button.visible is False

    MainWindow.set_permission_status(window, True, "", can_request=False)
    assert window.perm_summary.text.startswith("权限正常")
    assert window.home_perm_hint.visible is False


def test_diagnostics_reports_windows_elevation_state():
    data = {
        "version": "0.3.2",
        "python": "3.14.11",
        "platform": "Windows",
        "data_dir": "C:/data",
        "models_dir": "C:/models",
        "asr": {"ready_by_size": True, "missing_bytes": 0},
        "llm": {"ready": True, "model_title": "测试模型"},
        "input_permission": {"ok": True, "message": "", "elevated": False},
        "input_devices": [],
    }
    text = format_text(data)
    assert "Windows 运行权限: 普通权限" in text
    assert "建议以管理员身份运行" in text

    data["input_permission"]["elevated"] = True
    assert "Windows 运行权限: 管理员（已提权）" in format_text(data)
