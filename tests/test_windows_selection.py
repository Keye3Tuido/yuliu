"""Exercise Win32 selection metadata with a fake user32 on every test platform."""
import ctypes
import importlib.util
import os
import sys
import time
from types import SimpleNamespace
from unittest.mock import Mock

import pytest


@pytest.fixture
def editor(monkeypatch):
    # Load a private module so a Windows run cannot retain fake ctypes entry points.
    user = Mock()
    monkeypatch.setattr(ctypes, "WinDLL", lambda *args, **kwargs: user, raising=False)
    spec = importlib.util.find_spec("yuliu.system.windows")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    backend = module.WindowsInput()
    backend._quick = Mock(return_value=(10, 20, 30, 0))
    ctrl = SimpleNamespace(
        ClassName="Edit", ControlTypeName="EditControl", NativeWindowHandle=30,
        HasKeyboardFocus=True, IsEnabled=True, GetPropertyValue=lambda prop: False,
    )
    auto = SimpleNamespace(GetFocusedControl=lambda: ctrl, PropertyId=SimpleNamespace(
        IsPasswordProperty="secure", ValueIsReadOnlyProperty="readonly",
        IsValuePatternAvailableProperty="valuepattern",
    ), TextPatternRangeEndpoint=SimpleNamespace(Start=0, End=1),
        PatternId=SimpleNamespace(TextPattern=10014, TextPattern2=10024),
        TextAttributeId=SimpleNamespace(IsReadOnlyAttribute=40015))
    monkeypatch.setitem(sys.modules, "uiautomation", auto)
    def get_class(hwnd, buffer, size):
        buffer.value = ctrl.ClassName
        return len(buffer.value)
    user.GetClassNameW.side_effect = get_class
    user.IsWindowUnicode.return_value = True
    return backend, user, ctrl


def test_native_insert_uses_text_not_keyboard(editor):
    backend, user, _ = editor
    def dispatch(hwnd, message, left, right, flags, timeout, result):
        if message == 0xB0:
            left._obj.value = right._obj.value = 3
        else:
            assert (hwnd, message, left, right.value) == (30, 0xC2, 1, "Hello，世界😀")
        return 1
    user.SendMessageTimeoutW.side_effect = dispatch
    assert backend.get_caret().selection == (3, 3)
    backend.type_text("Hello，世界😀")
    assert user.SendMessageTimeoutW.call_count == 2
    user.SendInput.assert_not_called()


@pytest.mark.parametrize("name,start,end", [("Edit", 0, 0), ("RichEdit20W", 3, 7), ("RICHEDIT50W", 70000, 70000)])
def test_native_selection_uses_full_offsets(editor, name, start, end):
    backend, user, ctrl = editor
    ctrl.ClassName = name
    def query(hwnd, message, left, right, flags, timeout, packed):
        left._obj.value = start
        right._obj.value = end
        packed._obj.value = 0xFFFFFFFF if end > 65535 else start | (end << 16)
        return 1
    user.SendMessageTimeoutW.side_effect = query
    info = backend.get_caret()
    assert info.editable
    if start == end:
        assert info.selection == (start, end) and not info.selection_blocked
    else:
        assert info.append_only and info.selection is None and not info.selection_blocked
    hwnd, message, _, _, flags, timeout, _ = user.SendMessageTimeoutW.call_args.args
    assert (hwnd, message) == (30, 0xB0)
    assert flags & 2 and 0 < timeout <= 100


def test_native_selection_cold_timeout_retries_only_the_read(editor):
    backend, user, _ = editor
    def query(hwnd, message, left, right, flags, timeout, result):
        if timeout == 50:
            left._obj.value = 99
            return 0
        assert left._obj.value == 0xFFFFFFFF
        left._obj.value = right._obj.value = 7
        return 1
    user.SendMessageTimeoutW.side_effect = query
    assert backend.get_caret().selection == (7, 7)
    assert sum(call.args[5] for call in user.SendMessageTimeoutW.call_args_list) <= 500
    assert user.SendMessageTimeoutW.call_count == 2
    user.SendInput.assert_not_called()


@pytest.mark.parametrize("case", ["timeout", "unwritten", "partial", "reversed", "exception"])
def test_unconfirmed_selection_is_not_a_zero_caret(editor, case):
    backend, user, _ = editor
    def query(hwnd, message, left, right, flags, timeout, packed):
        if case == "exception":
            raise OSError("window destroyed")
        if case != "unwritten":
            left._obj.value = 4
        if case in ("reversed", "timeout"):
            right._obj.value = 3 if case == "reversed" else 4
        return int(case != "timeout")
    user.SendMessageTimeoutW.side_effect = query
    info = backend.get_caret()
    assert info.editable and info.selection is None
    assert info.append_only and not info.selection_blocked


@pytest.mark.parametrize("case", ["ansi", "virtual", "mismatch", "no_focus", "unknown_class"])
def test_unreliable_editors_never_receive_window_messages(editor, case):
    backend, user, ctrl = editor
    if case == "ansi":
        user.IsWindowUnicode.return_value = False
    elif case == "virtual":
        ctrl.NativeWindowHandle = 0
    elif case == "mismatch":
        ctrl.NativeWindowHandle = 31
    elif case == "no_focus":
        backend._quick.return_value = (10, 20, 0, 30)
    else:
        ctrl.ClassName = "Chrome_RenderWidgetHostHWND"
    info = backend.get_caret()
    assert info.editable and info.selection is None
    if case == "no_focus":
        # No focused child: keyboard input still goes to the foreground window.
        assert info.append_only
    user.SendMessageTimeoutW.assert_not_called()


@pytest.mark.parametrize("role", ["WindowsControl", "PaneControl", "UnknownControl"])
def test_custom_role_without_text_pattern_uses_terminal_append(editor, role):
    backend, user, ctrl = editor
    ctrl.ControlTypeName = role
    ctrl.ClassName = "Chrome_WidgetWin_1"
    ctrl.NativeWindowHandle = 0
    ctrl.GetRuntimeId = lambda: [20, 30, 4]
    ctrl.GetPropertyValue = lambda prop: None if prop == "readonly" else False
    ctrl.GetPattern = lambda pid: None
    info = backend.get_caret()
    assert info.editable and info.append_only
    assert info.selection is None and not info.collapsed and not info.selection_blocked


def test_password_field_skips_selection(editor):
    backend, user, ctrl = editor
    ctrl.GetPropertyValue = lambda key: key == "secure"
    assert not backend.get_caret().editable
    user.SendMessageTimeoutW.assert_not_called()


@pytest.mark.parametrize("value", [None, "raise"])
def test_unreadable_password_metadata_does_not_veto(editor, value):
    backend, _, ctrl = editor
    if value == "raise":
        ctrl.GetPropertyValue = Mock(side_effect=RuntimeError("unavailable"))
    else:
        ctrl.GetPropertyValue = lambda key: None
    info = backend.get_caret()
    assert info.editable and not info.secure


def test_focused_windows_ignores_uia_readonly_metadata(editor):
    backend, user, ctrl = editor
    ctrl.NativeWindowHandle = 0
    ctrl.ClassName = "Chrome_WidgetWin_1"
    ctrl.GetRuntimeId = lambda: [7, 10]
    ctrl.GetPropertyValue = lambda key: key == "readonly"
    info = backend.get_caret()
    assert info.editable and info.append_only
    user.SendMessageTimeoutW.assert_not_called()


def test_changed_focus_invalidates_caret(editor):
    backend, user, _ = editor
    backend._quick.side_effect = [(10, 20, 30, 0), (10, 20, 31, 0)]
    user.SendMessageTimeoutW.return_value = 0
    assert not backend.get_caret().editable


@pytest.mark.parametrize("count,comparison,collapsed", [
    (0, 0, False), (2, 0, False), (1, -1, False), (1, 0, True), (1, None, False),
])
def test_uia_only_proves_single_collapsed_range(editor, count, comparison, collapsed):
    backend, user, ctrl = editor
    ctrl.NativeWindowHandle = 0
    rng = Mock(spec=["CompareEndpoints", "GetAttributeValue", "GetBoundingRectangles", "Clone", "GetText"])
    rng.GetBoundingRectangles.return_value = [SimpleNamespace(left=2, top=3, right=2, bottom=23)]
    if comparison is None:
        rng.CompareEndpoints.side_effect = OSError("provider lost focus")
    else:
        rng.CompareEndpoints.return_value = comparison
    pattern = Mock()
    pattern.GetSelection.return_value = [rng] * count
    ctrl.GetTextPattern = lambda: pattern
    info = backend.get_caret()
    assert info.editable and info.selection is None and info.collapsed is collapsed
    assert not info.selection_blocked
    assert info.append_only == (not collapsed)
    pattern.GetSelection.assert_called_once_with()
    if count == 1:
        rng.CompareEndpoints.assert_called_once_with(0, rng, 1)
    else:
        rng.CompareEndpoints.assert_not_called()
    rng.GetText.assert_not_called()
    user.SendMessageTimeoutW.assert_not_called()


@pytest.mark.parametrize("index", [0, 3, 70000, 1000000])
def test_uia_measures_character_units_only_on_a_clone(editor, index):
    backend, user, ctrl = editor
    ctrl.NativeWindowHandle = 0
    ctrl.GetRuntimeId = lambda: [12, 4]
    caret = Mock(spec=["CompareEndpoints", "GetAttributeValue", "GetBoundingRectangles",
                       "Clone", "GetText", "Select", "MoveEndpointByUnit"])
    caret.CompareEndpoints.return_value = 0
    caret.Clone.return_value.MoveEndpointByUnit.side_effect = [-index, 0]
    ctrl.GetTextPattern = lambda: SimpleNamespace(GetSelection=lambda: [caret])
    info = backend.get_caret()
    assert info.selection is None and info.collapsed
    assert info.insertion_index == (index if index < 1000000 else None)
    caret.MoveEndpointByUnit.assert_not_called()
    caret.GetText.assert_not_called()
    caret.Select.assert_not_called()
    user.SendMessageTimeoutW.assert_not_called()


def test_wrapped_uia_range_compares_raw_com_interfaces(editor):
    backend, _, ctrl = editor
    ctrl.NativeWindowHandle = 0
    class Raw:
        def CompareEndpoints(self, start, other, end):
            if not isinstance(other, Raw):
                raise TypeError("expected IUIAutomationTextRange")
            return self.index - other.index - (self.length if end else 0)
    raw = Raw()
    raw.index, raw.length = 3, 0
    wrapper = SimpleNamespace(textRange=raw, CompareEndpoints=raw.CompareEndpoints)
    ctrl.GetTextPattern = lambda: SimpleNamespace(GetSelection=lambda: [wrapper])
    assert backend.get_caret().relative_caret
    assert backend.get_caret().position_step == 0
    raw.length = 1
    assert backend.get_caret().append_only


def test_generic_text_pattern_and_marker_ignore_visual_movement(editor):
    backend, _, ctrl = editor
    auto = sys.modules["uiautomation"]
    ctrl.NativeWindowHandle = 0
    ctrl.GetRuntimeId = lambda: [42, 9]
    ctrl.ControlTypeName = "ComboBoxControl"
    location = SimpleNamespace(index=4, x=12)

    class Range:
        def __init__(self):
            self.index = location.index

        def CompareEndpoints(self, start, other, end):
            return self.index - other.index

        def GetBoundingRectangles(self):
            return [SimpleNamespace(left=location.x, top=8, right=location.x, bottom=28)]

    pattern = SimpleNamespace(GetSelection=lambda: [Range()])
    ctrl.GetPattern = lambda pid: pattern if pid == auto.PatternId.TextPattern else None
    first = backend.get_caret()
    location.x += 24
    scrolled = backend.get_caret()
    assert first.collapsed and first.position_id is not None
    assert first.anchor != scrolled.anchor and first.position_id == scrolled.position_id
    location.index += 1
    moved = backend.get_caret()
    assert moved.anchor == scrolled.anchor and moved.position_id > first.position_id
    assert moved.position_step == 1
    location.index -= 1
    assert backend.get_caret().position_step == -1
    location.index += 1
    assert backend.get_caret().position_step == 1
    location.index -= 2  # Skipped the prior insertion boundary.
    assert backend.get_caret().position_step == 0
    ctrl.GetRuntimeId = lambda: [42, 10]
    assert backend.get_caret().position_id > moved.position_id


def test_text_pattern2_uses_inherited_selection_not_just_active_caret(editor):
    backend, _, ctrl = editor
    ctrl.NativeWindowHandle = 0
    ctrl.GetRuntimeId = lambda: [42]
    auto = sys.modules["uiautomation"]
    com = Mock()
    ctrl.GetTextPattern = lambda: None
    ctrl.GetPattern = lambda pid: SimpleNamespace(pattern=com) if pid == 10024 else None
    rng = Mock(spec=["CompareEndpoints", "GetAttributeValue", "GetBoundingRectangles", "Clone", "GetText"])
    rng.CompareEndpoints.return_value = 0
    rng.GetBoundingRectangles.return_value = []
    auto.TextPattern = Mock(return_value=SimpleNamespace(GetSelection=lambda: [rng]))
    assert backend.get_caret().collapsed
    rng.CompareEndpoints.return_value = -1
    assert backend.get_caret().append_only
    auto.TextPattern.assert_called_with(com)
    com.GetCaretRange.assert_not_called()
    rng.GetText.assert_not_called()


@pytest.mark.parametrize("role", ["EditControl", "DocumentControl", "ComboBoxControl"])
def test_virtual_writable_control_without_range_allows_terminal_insert_only(editor, role):
    backend, user, ctrl = editor
    ctrl.NativeWindowHandle = 0
    ctrl.ClassName = "Chrome_RenderWidgetHostHWND"
    ctrl.ControlTypeName = role
    ctrl.GetRuntimeId = lambda: [20, 30, 2]
    ctrl.GetPropertyValue = lambda prop: prop == "valuepattern"
    ctrl.GetPattern = lambda pid: None
    info = backend.get_caret()
    assert info.append_only and info.selection is None and not info.collapsed
    assert not info.selection_blocked and info.position_id is None
    ctrl.GetRuntimeId = lambda: [20, 30, 3]
    assert backend.get_caret().token != info.token
    ctrl.GetRuntimeId = lambda: []
    assert backend.get_caret().append_only
    user.SendMessageTimeoutW.assert_not_called()


@pytest.mark.parametrize("code", [
    0x80004001, -2147467262, 0x80040204,
    0x80070005, 0x80040201, 0x80004005,
])
def test_document_without_value_pattern_uses_terminal_append_on_any_selection_error(editor, code):
    backend, _, ctrl = editor
    ctrl.ControlTypeName = "DocumentControl"
    ctrl.ClassName = "RichEditBox"
    failure = OSError()
    failure.hresult = code
    pattern = Mock()
    pattern.GetSelection.side_effect = failure
    pattern.DocumentRange.GetAttributeValue.return_value = False
    ctrl.GetTextPattern = lambda: pattern
    info = backend.get_caret()
    assert info.editable and info.append_only and not info.selection_blocked
    pattern.DocumentRange.GetText.assert_not_called()
    pattern.DocumentRange.GetAttributeValue.return_value = True
    pattern.GetSelection.side_effect = None
    pattern.GetSelection.return_value = []
    info = backend.get_caret()
    assert info.editable and info.append_only


def test_document_without_uia_patterns_ignores_readonly_metadata(editor):
    backend, _, ctrl = editor
    ctrl.ControlTypeName = "DocumentControl"
    ctrl.ClassName = "RichEditBox"
    backend._quick.return_value = (10, 20, 30, 30)
    assert backend.get_caret().append_only
    backend._quick.return_value = (10, 20, 30, 31)
    assert backend.get_caret().append_only
    ctrl.GetPropertyValue = lambda prop: prop == "readonly"
    assert backend.get_caret().editable


def test_selection_errors_use_terminal_fallback_and_quick_focus_is_authoritative(editor):
    backend, _, ctrl = editor
    ctrl.NativeWindowHandle = 0
    ctrl.GetRuntimeId = lambda: [7, 10]
    ctrl.ControlTypeName = "DocumentControl"
    assert backend.get_caret().append_only
    ctrl.ControlTypeName = "EditControl"
    ctrl.GetTextPattern = lambda: SimpleNamespace(GetSelection=Mock(side_effect=OSError()))
    info = backend.get_caret()
    assert info.editable and info.append_only and not info.selection_blocked
    ctrl.HasKeyboardFocus = False
    assert backend.get_caret().editable
    backend._quick.return_value = (10, 20, 0, 30)
    info = backend.get_caret()
    assert info.editable and info.append_only
    backend._quick.return_value = None
    assert not backend.get_caret().editable


@pytest.mark.skipif(sys.platform != "win32", reason="native Windows Edit")
def test_hidden_windows_edit_reports_utf16_offsets_without_desktop_input():
    from yuliu.system import windows

    # A hidden, disposable HWND owned by this thread; never target the foreground app.
    api = ctypes.WinDLL("user32", use_last_error=True)
    api.CreateWindowExW.restype = ctypes.c_void_p
    hwnd = api.CreateWindowExW(0, "Edit", "甲😀乙", 0, 0, 0, 200, 50, None, None, None, None)
    assert hwnd
    try:
        for start, end in [(1, 3), (3, 3), (0, 0)]:
            api.SendMessageW(ctypes.c_void_p(hwnd), 0x00B1, start, end)  # EM_SETSEL
            assert windows._native_selection(hwnd, hwnd) == (start, end)
        api.SendMessageW(ctypes.c_void_p(hwnd), 0x00B1, 1, 3)
        api.SendMessageW(ctypes.c_void_p(hwnd), 0x00C2, 0, "测试")  # EM_REPLACESEL
        assert windows._native_selection(hwnd, hwnd) == (3, 3)
        value = ctypes.create_unicode_buffer(32)
        api.GetWindowTextW(ctypes.c_void_p(hwnd), value, len(value))
        assert value.value == "甲测试乙"
    finally:
        api.DestroyWindow(ctypes.c_void_p(hwnd))


@pytest.mark.skipif(sys.platform != "win32", reason="requires native Windows SendInput")
def test_windows_sendinput_types_and_corrects_in_own_edit():
    # Never synthesize keystrokes in a developer desktop during the normal suite.
    hosted = os.getenv("GITHUB_ACTIONS") == "true" and os.getenv("RUNNER_ENVIRONMENT") == "github-hosted"
    if not hosted and os.getenv("YULIU_TEST_ISOLATED_DESKTOP") != "1":
        pytest.skip("requires an isolated interactive Windows test desktop")
    from yuliu.system import windows

    api = ctypes.WinDLL("user32", use_last_error=True)
    api.CreateWindowExW.restype = api.GetFocus.restype = api.GetForegroundWindow.restype = ctypes.c_void_p
    hwnd = api.CreateWindowExW(0, "Edit", "", 0x80000080, 10, 10, 240, 60, None, None, None, None)
    assert hwnd
    handle = ctypes.c_void_p(hwnd)
    backend = windows.WindowsInput()
    try:
        api.ShowWindow(handle, 5)
        api.SetForegroundWindow(handle)
        api.SetFocus(handle)
        if api.GetForegroundWindow() != hwnd or api.GetFocus() != hwnd:
            pytest.skip("runner lacks an interactive foreground desktop; hidden Edit test still runs")

        def expect(text):
            deadline = time.monotonic() + 2
            msg = windows.wintypes.MSG()
            value = ctypes.create_unicode_buffer(32)
            while time.monotonic() < deadline:
                while api.PeekMessageW(ctypes.byref(msg), handle, 0, 0, 1):
                    api.TranslateMessage(ctypes.byref(msg))
                    api.DispatchMessageW(ctypes.byref(msg))
                api.GetWindowTextW(handle, value, len(value))
                if value.value == text:
                    break
                api.MsgWaitForMultipleObjects(0, None, False, 20, 0x04FF)
            assert value.value == text
            assert windows._native_selection(hwnd, hwnd) == (len(text), len(text))
            assert api.GetForegroundWindow() == hwnd and api.GetFocus() == hwnd

        expect("")
        backend.type_text("验证字")
        expect("验证字")
        backend.delete_backward(1)
        expect("验证")
        backend.type_text("中")
        expect("验证中")
    finally:
        api.DestroyWindow(handle)
