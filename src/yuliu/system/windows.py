"""Windows input adapter: UIA editability, caret bounds, and SendInput Unicode."""
from __future__ import annotations

import ctypes
import time
from ctypes import wintypes

from .base import CaretInfo, InputError

ULONG_PTR = ctypes.c_size_t
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_UNICODE = 0x0004
INPUT_KEYBOARD = 1
VK_BACK = 0x08
TOKEN_QUERY = 0x0008
TOKEN_ELEVATION = 20
EM_GETSEL = 0x00B0
SMTO_ABORTIFHUNG = 0x0002
SMTO_ERRORONEXIT = 0x0020
_EDIT_CLASSES = {"edit", "richedit20w", "richedit50w", "richeditd2d", "richeditd2dpt"}


class _MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wintypes.LONG),
        ("dy", wintypes.LONG),
        ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class _KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD),
        ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class _HARDWAREINPUT(ctypes.Structure):
    _fields_ = [("uMsg", wintypes.DWORD), ("wParamL", wintypes.WORD), ("wParamH", wintypes.WORD)]


class _INPUTUNION(ctypes.Union):
    _fields_ = [("mi", _MOUSEINPUT), ("ki", _KEYBDINPUT), ("hi", _HARDWAREINPUT)]


class _INPUT(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("union", _INPUTUNION)]


class _GUITHREADINFO(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("flags", wintypes.DWORD),
        ("hwndActive", wintypes.HWND),
        ("hwndFocus", wintypes.HWND),
        ("hwndCapture", wintypes.HWND),
        ("hwndMenuOwner", wintypes.HWND),
        ("hwndMoveSize", wintypes.HWND),
        ("hwndCaret", wintypes.HWND),
        ("rcCaret", wintypes.RECT),
    ]


class _TOKEN_ELEVATION(ctypes.Structure):
    _fields_ = [("TokenIsElevated", wintypes.DWORD)]


_user32 = ctypes.WinDLL("user32", use_last_error=True)
_user32.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(_INPUT), ctypes.c_int]
_user32.SendInput.restype = wintypes.UINT
_user32.GetForegroundWindow.restype = wintypes.HWND
_user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
_user32.GetWindowThreadProcessId.restype = wintypes.DWORD
_user32.GetGUIThreadInfo.argtypes = [wintypes.DWORD, ctypes.POINTER(_GUITHREADINFO)]
_user32.GetGUIThreadInfo.restype = wintypes.BOOL
_user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
_user32.GetClassNameW.restype = ctypes.c_int
_user32.IsWindowUnicode.argtypes = [wintypes.HWND]
_user32.IsWindowUnicode.restype = wintypes.BOOL
# EM_GETSEL uses two output pointers for WPARAM and LPARAM, not the packed 16-bit result.
_user32.SendMessageTimeoutW.argtypes = [
    wintypes.HWND, wintypes.UINT, ctypes.POINTER(wintypes.DWORD), ctypes.POINTER(wintypes.DWORD),
    wintypes.UINT, wintypes.UINT, ctypes.POINTER(ULONG_PTR),
]
_user32.SendMessageTimeoutW.restype = ctypes.c_ssize_t


def _native_selection(ctrl: object, focus: int) -> tuple[int, int] | None:
    # UIA TextPattern bounds are pixels. Its Character unit can be a grapheme,
    # not a UTF-16 offset. Never fetch text to reconstruct an index.
    try:
        if not focus or int(ctrl.NativeWindowHandle or 0) != focus:
            return None
        name = ctypes.create_unicode_buffer(64)
        if not _user32.GetClassNameW(focus, name, len(name)):
            return None
        if name.value.lower() not in _EDIT_CLASSES or not _user32.IsWindowUnicode(focus):
            return None
        start, end = wintypes.DWORD(0xFFFFFFFF), wintypes.DWORD(0xFFFFFFFF)
        result = ULONG_PTR()
        ok = _user32.SendMessageTimeoutW(
            focus, EM_GETSEL, ctypes.byref(start), ctypes.byref(end),
            SMTO_ABORTIFHUNG | SMTO_ERRORONEXIT, 50, ctypes.byref(result),
        )
        if ok and start.value <= end.value <= 0x7FFFFFFF:
            return start.value, end.value
    except Exception:
        # Stale UIA elements or inaccessible windows cannot prove a caret position.
        return None
    return None


def _event(scan: int = 0, vk: int = 0, flags: int = 0) -> _INPUT:
    item = _INPUT()
    item.type = INPUT_KEYBOARD
    item.union.ki = _KEYBDINPUT(wVk=vk, wScan=scan, dwFlags=flags, time=0, dwExtraInfo=0)
    return item


def _send(items: list[_INPUT]) -> None:
    if not items:
        return
    array = (_INPUT * len(items))(*items)
    sent = _user32.SendInput(len(items), array, ctypes.sizeof(_INPUT))
    if sent != len(items):
        err = ctypes.get_last_error()
        raise InputError(f"系统拒绝了合成输入（{sent}/{len(items)}，错误 {err}）")


def _send_unicode(text: str) -> None:
    raw = text.encode("utf-16-le")
    units = [int.from_bytes(raw[i:i + 2], "little") for i in range(0, len(raw), 2)]
    for offset in range(0, len(units), 96):
        batch = units[offset:offset + 96]
        events: list[_INPUT] = []
        for unit in batch:
            events.append(_event(scan=unit, flags=KEYEVENTF_UNICODE))
            events.append(_event(scan=unit, flags=KEYEVENTF_UNICODE | KEYEVENTF_KEYUP))
        _send(events)
        time.sleep(0.001)


def _send_backspaces(count: int) -> None:
    # RichEdit/WinUI drops backspaces packed into one SendInput batch. One
    # pair per call with a short pause is reliable in Notepad, browsers and
    # Electron inputs. Typical revisions remove 1-8 characters.
    for _ in range(count):
        _send([_event(vk=VK_BACK), _event(vk=VK_BACK, flags=KEYEVENTF_KEYUP)])
        time.sleep(0.016)


def _current_token_is_elevated() -> bool:
    """Return the current process token's TokenElevation flag."""
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
    kernel32.GetCurrentProcess.argtypes = []
    kernel32.GetCurrentProcess.restype = wintypes.HANDLE
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.CloseHandle.restype = wintypes.BOOL
    advapi32.OpenProcessToken.argtypes = [
        wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE)
    ]
    advapi32.OpenProcessToken.restype = wintypes.BOOL
    advapi32.GetTokenInformation.argtypes = [
        wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p,
        wintypes.DWORD, ctypes.POINTER(wintypes.DWORD),
    ]
    advapi32.GetTokenInformation.restype = wintypes.BOOL
    token = wintypes.HANDLE()
    if not advapi32.OpenProcessToken(
        kernel32.GetCurrentProcess(), TOKEN_QUERY, ctypes.byref(token)
    ):
        return False
    try:
        elevation = _TOKEN_ELEVATION()
        returned = wintypes.DWORD()
        if not advapi32.GetTokenInformation(
            token, TOKEN_ELEVATION, ctypes.byref(elevation),
            ctypes.sizeof(elevation), ctypes.byref(returned),
        ):
            return False
        return bool(elevation.TokenIsElevated)
    finally:
        kernel32.CloseHandle(token)


def is_process_elevated() -> bool:
    """Return whether the current Windows process is running elevated."""
    try:
        return _current_token_is_elevated()
    except Exception:
        return False


class WindowsInput:
    name = "windows"
    _EDIT_ROLES = {"EditControl", "DocumentControl", "ComboBoxControl"}

    def __init__(self) -> None:
        try:
            ctypes.windll.ole32.CoInitialize(None)
        except Exception:
            pass
        self._quick_cache = None

    # -- fast Win32 context ---------------------------------------------
    def _quick(self) -> tuple[int, int, int, int] | None:
        fg = _user32.GetForegroundWindow()
        if not fg:
            return None
        pid = wintypes.DWORD()
        tid = _user32.GetWindowThreadProcessId(fg, ctypes.byref(pid))
        info = _GUITHREADINFO()
        info.cbSize = ctypes.sizeof(_GUITHREADINFO)
        ok = _user32.GetGUIThreadInfo(tid, ctypes.byref(info))
        focus = int(info.hwndFocus or 0) if ok else 0
        caret = int(info.hwndCaret or 0) if ok else 0
        return int(fg), int(pid.value), focus, caret

    def _quick_prefix(self) -> str:
        quick = self._quick()
        if quick is None:
            return ""
        fg, _pid, focus, _caret = quick
        return f"{fg}:{focus}"

    # -- permissions -----------------------------------------------------
    def permissions_ok(self) -> tuple[bool, str]:
        return True, ""

    def is_elevated(self) -> bool:
        return is_process_elevated()

    def prompt_permissions(self) -> None:
        return

    # -- editability / caret --------------------------------------------
    def get_caret(self) -> CaretInfo:
        quick = self._quick()
        if quick is None:
            return CaretInfo(False, reason="没有前台窗口")
        prefix = f"{quick[0]}:{quick[2]}"
        try:
            import uiautomation as auto
        except Exception:
            return CaretInfo(False, token=prefix, reason="缺少 Windows UIAutomation 支持，请重新运行安装脚本")
        try:
            ctrl = auto.GetFocusedControl()
        except Exception as exc:
            return CaretInfo(False, token=prefix, reason=f"无法读取当前输入焦点（{type(exc).__name__}）")
        if ctrl is None:
            return CaretInfo(False, token=prefix, reason="没有可读取的输入焦点")
        try:
            role = str(ctrl.ControlTypeName)
            class_name = str(ctrl.ClassName)
            control_label = f"{role}:{class_name}"
            if not bool(ctrl.IsEnabled):
                return CaretInfo(False, token=prefix, control=control_label, reason="当前焦点控件已禁用")
            try:
                has_focus = bool(ctrl.HasKeyboardFocus)
            except Exception:
                has_focus = True
            if not has_focus:
                return CaretInfo(False, token=prefix, control=control_label, reason="键盘焦点不在可编辑控件上")
            pid = auto.PropertyId
            password = bool(self._prop(ctrl, pid.IsPasswordProperty, False))
            if password:
                return CaretInfo(False, token=prefix, control=control_label, secure=True,
                                 reason="密码或安全输入框不支持听写")
            if role not in self._EDIT_ROLES:
                return CaretInfo(False, token=prefix, control=control_label,
                                 reason=f"当前焦点是{role}，不是可编辑输入框")
            read_only = self._prop(ctrl, pid.ValueIsReadOnlyProperty, None)
            if read_only is True:
                return CaretInfo(False, token=prefix, control=control_label, reason="当前输入框为只读")
            runtime = ""
            try:
                get_rid = getattr(ctrl, "GetRuntimeId", None)
                if get_rid is not None:
                    runtime = ",".join(str(x) for x in (get_rid() or []))
            except Exception:
                runtime = ""
            if not runtime:
                runtime = f"{int(getattr(ctrl, 'NativeWindowHandle', 0) or 0)}"
            token = prefix + ":" + runtime
            try:
                selections = ctrl.GetTextPattern().GetSelection() or []
            except Exception:
                selections = []
            x, y, height = self._caret_point(ctrl, selections)
            selection = _native_selection(ctrl, quick[2])
            collapsed = False
            if selection is None and len(selections) == 1:
                # A single degenerate UIA range proves insertion is non-destructive,
                # but cannot authorize later backspaces without a UTF-16 offset.
                try:
                    only = selections[0]
                    endpoint = auto.TextPatternRangeEndpoint
                    collapsed = only.CompareEndpoints(endpoint.Start, only, endpoint.End) == 0
                except Exception:
                    pass
            if self._quick_prefix() != prefix:
                return CaretInfo(False, token=prefix, reason="读取光标时输入焦点已改变")
            return CaretInfo(True, x=x, y=y, height=height, token=token,
                             control=control_label, selection=selection, collapsed=collapsed)
        except Exception as exc:
            return CaretInfo(False, token=prefix, reason=f"读取输入框状态失败（{type(exc).__name__}）")

    @staticmethod
    def _prop(ctrl: object, property_id: object, default: object) -> object:
        try:
            value = ctrl.GetPropertyValue(property_id)
        except Exception:
            return default
        return default if value is None else value

    @staticmethod
    def _caret_point(ctrl: object, selections: list) -> tuple[int, int, int]:
        # TextPattern selection bounds are the true caret on WinUI RichEdit
        # and most Chromium/Electron inputs.
        try:
            rects: list[tuple[float, float, float, float]] = []
            for selection in selections:
                for rect in selection.GetBoundingRectangles():
                    try:
                        rects.append((float(rect.left), float(rect.top), float(rect.right), float(rect.bottom)))
                    except Exception:
                        continue
            if rects:
                left, top, right, bottom = rects[-1]
                height = max(16.0, bottom - top)
                return int(round(left)), int(round(top)), int(round(height))
        except Exception:
            pass
        try:
            box = ctrl.BoundingRectangle
            left, top = int(box.left), int(box.top)
            height = max(24, min(48, int(box.bottom - box.top)))
            return left + 24, top + 12, height
        except Exception:
            return 120, 120, 24

    def still_same(self, info: CaretInfo) -> bool:
        if not info.token:
            return False
        prefix = info.token.split(":", 2)
        if len(prefix) < 2:
            return False
        return f"{prefix[0]}:{prefix[1]}" == self._quick_prefix()

    # -- input injection --------------------------------------------------
    def type_text(self, text: str) -> None:
        if not text:
            return
        _send_unicode(text)

    def delete_backward(self, count: int) -> None:
        if count > 0:
            _send_backspaces(int(count))
