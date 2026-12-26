"""macOS input adapter using Accessibility (AX) for focus and pynput for typing.

This code path is implemented but requires a real macOS machine for release
verification. It deliberately fails closed when Accessibility is unavailable.
"""
from __future__ import annotations

import plistlib
import subprocess
import sys
import threading
from pathlib import Path
import time
from typing import Any

from .base import CaretInfo, InputError

_EDIT_ROLES = {"AXTextField", "AXTextArea", "AXSearchField", "AXComboBox"}
_SECURE_ROLES = {"AXSecureTextField"}


def _missing_reason(exc: Exception) -> str:
    return "macOS 输入依赖缺失，请安装 yuliu[macos]（ApplicationServices 与 Quartz）"


class MacInput:
    name = "macos"

    def __init__(self) -> None:
        self._as = None
        self._quartz = None
        self._focus_element: Any = None
        self._focus_serial = 0

    def _load(self) -> bool:
        if self._as is not None:
            return True
        try:
            import ApplicationServices as AS  # type: ignore
            import Quartz  # type: ignore
        except Exception:
            return False
        self._as = AS
        self._quartz = Quartz
        return True

    # -- permissions -----------------------------------------------------
    def permissions_ok(self) -> tuple[bool, str]:
        if not self._load():
            return False, _missing_reason(ImportError())
        try:
            if self._as.AXIsProcessTrusted():
                return True, ""
        except Exception:
            return False, "未能读取辅助功能状态，请稍后点“重新检查”。"
        return False, ("请在 macOS 辅助功能中开启语流。更新后若旧开关无效，"
                       "点击下方“修复旧授权”，无需手动删除条目。")

    def prompt_permissions(self) -> None:
        # macOS owns the asynchronous prompt. Never open Settings behind it,
        # even if the call returns False (the result describes current trust).
        if not self._load():
            raise RuntimeError(_missing_reason(ImportError()))
        self._as.AXIsProcessTrustedWithOptions({self._as.kAXTrustedCheckOptionPrompt: True})

    def renew_accessibility(self) -> None:
        """Requires explicit repair or opt-in on the immediately preceding upgrade."""
        if sys.platform != "darwin" or not getattr(sys, "frozen", False) or not self._load():
            raise RuntimeError("只能在正式应用中重新授权。")
        exe = Path(sys.executable).resolve()
        if exe.parts[-3:] != ("Contents", "MacOS", "Yuliu") or exe.parents[2].suffix != ".app":
            raise RuntimeError("请从已安装的应用启动。")
        # The bundle ID is fixed: never take a reset target from a setting, CLI or update.
        bundle_id = "io.yuliu.app"
        with (exe.parents[1] / "Info.plist").open("rb") as info:
            if plistlib.load(info).get("CFBundleIdentifier") != bundle_id:
                raise RuntimeError("此包不是语流，已停止重新授权。")
        if self._as.AXIsProcessTrusted():
            return
        subprocess.run(["/usr/bin/tccutil", "reset", "Accessibility", bundle_id],
                       check=True, timeout=5, capture_output=True)
        self.prompt_permissions()

    # -- AX helpers ------------------------------------------------------
    @staticmethod
    def _attr(as_mod: Any, element: Any, name: str) -> Any:
        try:
            result = as_mod.AXUIElementCopyAttributeValue(element, name, None)
            if isinstance(result, tuple) and len(result) == 2:
                err, value = result
                return value if err == 0 else None
            return result
        except Exception:
            return None

    @staticmethod
    def _typed_value(as_mod: Any, value: Any, value_type: str) -> Any:
        if value is None:
            return None
        try:
            result = as_mod.AXValueGetValue(value, getattr(as_mod, value_type), None)
            if isinstance(result, tuple) and len(result) == 2:
                ok, typed = result
                return typed if ok else None
            return result
        except Exception:
            return None

    def _selection(self, as_mod: Any, element: Any, selected: Any) -> tuple[int, int] | None:
        """AX CFRange uses UTF-16 offsets. Never infer them from the visual anchor."""
        value = self._typed_value(as_mod, selected, "kAXValueCFRangeType")
        if value is None:
            return None
        try:
            if isinstance(value, tuple):
                start, length = value
            else:
                start, length = value.location, value.length
            # Reject kCFNotFound, NSNotFound, invalid types and overflowing endpoints.
            if type(start) is not int or type(length) is not int or min(start, length) < 0:
                return None
            end = start + length
            if end >= sys.maxsize:
                return None
            # Some editors expose a primary selection even for multiple carets.
            ranges = self._attr(as_mod, element, "AXSelectedTextRanges")
            if ranges is not None:
                if len(ranges) != 1 or not as_mod.CFEqual(ranges[0], selected):
                    return None
            return start, end
        except Exception:
            return None

    def _caret_box(self, as_mod: Any, element: Any, selected: Any) -> tuple[float, float, float] | None:
        """Use AXSelectedTextRange + AXBoundsForRange; return x, y, height."""
        if selected is None:
            return None
        try:
            result = as_mod.AXUIElementCopyParameterizedAttributeValue(
                element, "AXBoundsForRange", selected, None
            )
            if not (isinstance(result, tuple) and len(result) == 2 and result[0] == 0):
                return None
            bounds = result[1]
            rect = self._typed_value(as_mod, bounds, "kAXValueCGRectType")
            if rect is None:
                return None
            origin = getattr(rect, "origin", None)
            size = getattr(rect, "size", None)
            if origin is not None and size is not None:
                return float(origin.x), float(origin.y), max(16.0, float(size.height))
            # Some PyObjC versions return ((x, y), (w, h)).
            if isinstance(rect, tuple) and len(rect) == 2:
                (x, y), (_w, h) = rect
                return float(x), float(y), max(16.0, float(h))
        except Exception:
            return None
        return None

    def _focused_element(self, as_mod: Any) -> Any:
        try:
            system = as_mod.AXUIElementCreateSystemWide()
            return self._attr(as_mod, system, "AXFocusedUIElement")
        except Exception:
            return None

    # -- editability / caret --------------------------------------------
    def get_caret(self) -> CaretInfo:
        if not self._load():
            return CaretInfo(False, reason=_missing_reason(ImportError()))
        as_mod = self._as
        ok, reason = self.permissions_ok()
        if not ok:
            return CaretInfo(False, reason=reason)
        try:
            element = self._focused_element(as_mod)
            if element is None:
                return CaretInfo(False, reason="没有可读取的输入焦点")
            role = self._attr(as_mod, element, "AXRole")
            subrole = self._attr(as_mod, element, "AXSubrole")
            if subrole in _SECURE_ROLES or role in _SECURE_ROLES:
                return CaretInfo(False, secure=True, control=str(role), reason="密码或安全输入框不支持听写")
            enabled = self._attr(as_mod, element, "AXEnabled")
            if enabled is False:
                return CaretInfo(False, control=str(role), reason="当前焦点控件已禁用")
            if role not in _EDIT_ROLES:
                return CaretInfo(False, control=str(role), reason=f"当前焦点是 {role}，不是可编辑输入框")
            # If the value attribute explicitly reports not-settable, treat it
            # as read-only. Some web editors do not expose this attribute; fail
            # open only when the API gives a definite False for a straightforward
            # text field.
            settable = None
            try:
                res = as_mod.AXUIElementIsAttributeSettable(element, "AXValue", None)
                if isinstance(res, tuple) and len(res) == 2:
                    settable = bool(res[1]) if res[0] == 0 else None
                elif isinstance(res, bool):
                    settable = res
            except Exception:
                settable = None
            if settable is False and role in {"AXTextField", "AXComboBox"}:
                return CaretInfo(False, control=str(role), reason="当前输入框可能为只读")
            # PyObjC may wrap the same AXUIElementRef in a different Python
            # object on every poll. Compare native controls, not proxy addresses.
            if self._focus_element is None or not as_mod.CFEqual(self._focus_element, element):
                self._focus_element = element
                self._focus_serial += 1
            token = f"{self._focus_serial}:{role}:{subrole}"
            selected = self._attr(as_mod, element, "AXSelectedTextRange")
            if selected is None:
                # Some editors expose only the plural AX range attribute.
                ranges = self._attr(as_mod, element, "AXSelectedTextRanges")
                if ranges is not None and len(ranges) == 1:
                    selected = ranges[0]
            selection = self._selection(as_mod, element, selected)
            box = self._caret_box(as_mod, element, selected)
            if box is None:
                # Best-effort visual anchor if bounds are unavailable.
                pos = self._typed_value(as_mod, self._attr(as_mod, element, "AXPosition"), "kAXValueCGPointType")
                size = self._typed_value(as_mod, self._attr(as_mod, element, "AXSize"), "kAXValueCGSizeType")
                if pos is not None and size is not None:
                    box = (float(pos.x) + float(size.width) - 16.0, float(pos.y) + 12.0, 24.0)
                else:
                    try:
                        loc = self._quartz.CGEventGetLocation(self._quartz.CGEventCreate(None))
                        box = (float(loc.x) + 16.0, float(loc.y) + 16.0, 24.0)
                    except Exception:
                        box = (120.0, 120.0, 24.0)
            x, y, height = box
            return CaretInfo(True, x=int(round(x)), y=int(round(y)), height=int(round(height)),
                             token=token, control=str(role), selection=selection)
        except Exception as exc:
            return CaretInfo(False, reason=f"读取输入焦点失败（{type(exc).__name__}）")

    def still_same(self, info: CaretInfo) -> bool:
        if not info.token:
            return False
        current = self.get_caret()
        return current.editable and current.token == info.token

    # -- input injection --------------------------------------------------
    def _controller(self) -> Any:
        try:
            from pynput.keyboard import Controller  # type: ignore
        except Exception as exc:
            raise InputError(f"无法加载键盘控制器：{exc}") from exc
        return Controller()

    def type_text(self, text: str) -> None:
        if not text:
            return
        try:
            self._controller().type(text)
            time.sleep(0.008)
        except Exception as exc:
            raise InputError(f"无法合成文字输入：{type(exc).__name__}") from exc

    def delete_backward(self, count: int) -> None:
        if count <= 0:
            return
        try:
            from pynput.keyboard import Key
            controller = self._controller()
            for _ in range(count):
                controller.press(Key.backspace)
                controller.release(Key.backspace)
                time.sleep(0.016)
        except Exception as exc:
            raise InputError(f"无法合成退格输入：{type(exc).__name__}") from exc


class MacHotkeys:
    """Observe other apps on the AppKit main loop; never query Carbon on a worker."""

    def __init__(self, press, release, click, error):
        self.error = error
        self.press, self.release, self.click = press, release, click
        self.monitor = None

    def start(self):
        if threading.current_thread() is not threading.main_thread():
            raise RuntimeError("macOS 全局快捷键必须在主线程注册")
        import AppKit as ns

        self.ns = ns
        self.modifiers = {
            "cmd": ns.NSEventModifierFlagCommand, "ctrl": ns.NSEventModifierFlagControl,
            "shift": ns.NSEventModifierFlagShift, "alt": ns.NSEventModifierFlagOption,
            "caps_lock": ns.NSEventModifierFlagCapsLock,
        }
        self.mouse_mask = (ns.NSEventMaskLeftMouseDown | ns.NSEventMaskRightMouseDown
                           | ns.NSEventMaskOtherMouseDown)
        mask = ns.NSEventMaskKeyDown | ns.NSEventMaskKeyUp | ns.NSEventMaskFlagsChanged | self.mouse_mask
        self.monitor = ns.NSEvent.addGlobalMonitorForEventsMatchingMask_handler_(mask, self._event)
        if self.monitor is None:
            raise RuntimeError("未能注册 macOS 全局事件监听")

    def stop(self):
        if self.monitor is not None:
            self.ns.NSEvent.removeMonitor_(self.monitor)
            self.monitor = None

    def _event(self, event):
        # Do not propagate a Python exception across the Objective-C callback.
        try:
            self._dispatch(event)
        except Exception as exc:
            self.error(f"无法处理系统快捷键：{type(exc).__name__}")

    def _dispatch(self, event):
        kind = event.type()
        if self.mouse_mask & (1 << kind):
            self.click(0, 0, None, True)
            return
        flags = event.modifierFlags()
        for token, mask in self.modifiers.items():
            (self.press if flags & mask else self.release)(token)
        if kind == self.ns.NSEventTypeFlagsChanged:
            return
        text = event.charactersIgnoringModifiers() or ""
        token = {49: "space", 36: "enter", 76: "enter", 48: "tab", 53: "esc"}.get(event.keyCode())
        if not token and len(text) == 1 and 0xF704 <= ord(text) <= 0xF71B:
            token = f"f{ord(text) - 0xF703}"
        action = self.press if kind == self.ns.NSEventTypeKeyDown else self.release
        action(token or text.lower() or "other")
