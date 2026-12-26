"""Exercise Win32 selection metadata with a fake user32 on every test platform."""
import ctypes
import importlib.util
import sys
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
    backend = module.WindowsInput.__new__(module.WindowsInput)
    backend._quick = Mock(return_value=(10, 20, 30, 0))
    ctrl = SimpleNamespace(
        ClassName="Edit", ControlTypeName="EditControl", NativeWindowHandle=30,
        HasKeyboardFocus=True, IsEnabled=True, GetPropertyValue=lambda prop: False,
    )
    auto = SimpleNamespace(GetFocusedControl=lambda: ctrl, PropertyId=SimpleNamespace(
        IsPasswordProperty="secure", ValueIsReadOnlyProperty="readonly",
    ), TextPatternRangeEndpoint=SimpleNamespace(Start=0, End=1))
    monkeypatch.setitem(sys.modules, "uiautomation", auto)
    def get_class(hwnd, buffer, size):
        buffer.value = ctrl.ClassName
        return len(buffer.value)
    user.GetClassNameW.side_effect = get_class
    user.IsWindowUnicode.return_value = True
    return backend, user, ctrl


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
    assert info.editable and info.selection == (start, end)
    hwnd, message, _, _, flags, timeout, _ = user.SendMessageTimeoutW.call_args.args
    assert (hwnd, message) == (30, 0xB0)
    assert flags & 2 and 0 < timeout <= 100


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
    user.SendMessageTimeoutW.assert_not_called()


@pytest.mark.parametrize("prop", ["secure", "readonly"])
def test_disallowed_field_skips_selection(editor, prop):
    backend, user, ctrl = editor
    ctrl.GetPropertyValue = lambda key: key == prop
    assert not backend.get_caret().editable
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
    rng = Mock()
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
    pattern.GetSelection.assert_called_once_with()
    if count == 1:
        rng.CompareEndpoints.assert_called_once_with(0, rng, 1)
    else:
        rng.CompareEndpoints.assert_not_called()
    rng.GetText.assert_not_called()
    user.SendMessageTimeoutW.assert_not_called()
