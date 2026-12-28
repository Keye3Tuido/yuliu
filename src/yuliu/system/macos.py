"""macOS input adapter using Accessibility (AX) for focus and pynput for typing.

This code path is implemented but requires a real macOS machine for release
verification. It deliberately fails closed when Accessibility is unavailable.
"""
from __future__ import annotations

import os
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
        return False, ("请在 macOS 辅助功能中开启语流。若旧开关已开却无效，"
                       "点击“授权辅助功能”即可清理并重新请求，无需手动删除条目。")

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

    def _bounds_box(self, as_mod: Any, bounds: Any) -> tuple[float, float, float] | None:
        try:
            rect = self._typed_value(as_mod, bounds, "kAXValueCGRectType")
            if rect is None:
                return None
            origin = getattr(rect, "origin", None)
            size = getattr(rect, "size", None)
            if origin is not None and size is not None:
                x, y, h = origin.x, origin.y, size.height
            elif isinstance(rect, tuple) and len(rect) == 2:
                (x, y), (_w, h) = rect
            else:
                return None
            if h > 0:
                return float(x), float(y), max(16.0, float(h))
        except Exception:
            pass
        return None

    def _caret_box(self, as_mod: Any, element: Any, selected: Any) -> tuple[float, float, float] | None:
        """Range bounds when supported; otherwise query the caret text marker."""
        if selected is None:
            return None
        try:
            result = as_mod.AXUIElementCopyParameterizedAttributeValue(
                element, "AXBoundsForRange", selected, None
            )
            if isinstance(result, tuple) and len(result) == 2 and result[0] == 0:
                box = self._bounds_box(as_mod, result[1])
                if box is not None:
                    return box
            # Electron editors can return a zero rectangle here while their
            # text marker API still supplies the live caret glyph rectangle.
            marker = self._attr(as_mod, element, "AXSelectedTextMarkerRange")
            if marker is not None:
                result = as_mod.AXUIElementCopyParameterizedAttributeValue(
                    element, "AXBoundsForTextMarkerRange", marker, None
                )
                if isinstance(result, tuple) and len(result) == 2 and result[0] == 0:
                    return self._bounds_box(as_mod, result[1])
        except Exception:
            pass
        return None

    def _editor_anchor(self, ax, element, selected, selection):
        pos = self._typed_value(ax, self._attr(ax, element, "AXPosition"), "kAXValueCGPointType")
        size = self._typed_value(ax, self._attr(ax, element, "AXSize"), "kAXValueCGSizeType")
        frame = None
        if pos is not None and size is not None:
            x, y = (pos.x, pos.y) if hasattr(pos, "x") else pos
            w, h = (size.width, size.height) if hasattr(size, "width") else size
            if 0 < w < 100000 and 0 < h < 100000:
                frame = x, y, w, h

        def valid(box):
            if box is None:
                return False
            cx, cy, ch = box
            if (cx == cy == 0) or not (0 < ch <= 256 and abs(cx) < 100000 and abs(cy) < 100000):
                return False
            return not frame or (x - 2 <= cx <= x + w + 2 and y - 2 <= cy <= y + h + 2)

        box = self._caret_box(ax, element, selected)
        if valid(box):
            return box
        # Some providers expose glyph bounds but no empty-range bounds.
        if selection and selection[0] == selection[1] and selection[0] > 0:
            try:
                previous = ax.AXValueCreate(ax.kAXValueCFRangeType, (selection[0] - 1, 1))
                box = self._caret_box(ax, element, previous)
                if valid(box):
                    return box
            except Exception:
                pass
        if frame:
            return x + min(8, w / 2), y + max(0, h - 24), min(24, h)
        return None

    def _focused_element(self, as_mod: Any) -> Any:
        try:
            system = as_mod.AXUIElementCreateSystemWide()
            return self._attr(as_mod, system, "AXFocusedUIElement")
        except Exception:
            return None

    # -- editability / caret --------------------------------------------
    def _generic_caret(self, token: str, role: object) -> CaretInfo:
        return CaretInfo(True, x=120, y=120, height=24, token=token,
                         control=str(role), append_only=True)

    def _unreadable_focus_caret(self) -> CaretInfo:
        # AX may expose no focused element (custom windows or some panels).
        # The OS still routes synthetic keyboard events to the frontmost app.
        if self._focus_element is not None:
            self._focus_serial += 1
        self._focus_element = None
        pid = 0
        try:
            import AppKit  # type: ignore
            app = AppKit.NSWorkspace.sharedWorkspace().frontmostApplication()
            if app is not None:
                pid = int(app.processIdentifier() or 0)
        except Exception:
            pid = 0
        if pid <= 0:
            try:
                windows = self._quartz.CGWindowListCopyWindowInfo(
                    self._quartz.kCGWindowListOptionOnScreenOnly,
                    self._quartz.kCGNullWindowID,
                ) or []
                for info in windows:
                    if int(info.get("kCGWindowLayer", 0)) != 0:
                        continue
                    candidate = int(info.get("kCGWindowOwnerPID", 0) or 0)
                    if candidate > 0:
                        pid = candidate
                        break
            except Exception:
                pid = 0
        token = f"front:{pid}:{self._focus_serial}"
        return self._generic_caret(token, "AXUnknown")

    def get_caret(self) -> CaretInfo:
        if not self._load():
            return CaretInfo(False, reason=_missing_reason(ImportError()))
        as_mod = self._as
        ok, reason = self.permissions_ok()
        if not ok:
            return CaretInfo(False, reason=reason)
        token = None
        try:
            element = self._focused_element(as_mod)
            if element is None:
                return self._unreadable_focus_caret()
            role = self._attr(as_mod, element, "AXRole")
            subrole = self._attr(as_mod, element, "AXSubrole")
            if subrole in _SECURE_ROLES or role in _SECURE_ROLES:
                return CaretInfo(False, secure=True, control=str(role), reason="密码或安全输入框不支持听写")
            # PyObjC may wrap the same AXUIElementRef in a different Python
            # object on every poll. Compare native controls, not proxy addresses.
            if self._focus_element is None or not as_mod.CFEqual(self._focus_element, element):
                self._focus_element = element
                self._focus_serial += 1
            token = f"{self._focus_serial}:{role}:{subrole}"
            # Focus exists. Role, enabled and read-only metadata are not vetoes:
            # use the precise writing path when possible, otherwise append only.
            enabled = self._attr(as_mod, element, "AXEnabled")
            if enabled is False or role not in _EDIT_ROLES:
                return self._generic_caret(token, role)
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
                return self._generic_caret(token, role)
            selected = self._attr(as_mod, element, "AXSelectedTextRange")
            if selected is None:
                ranges = self._attr(as_mod, element, "AXSelectedTextRanges")
                if ranges is not None and len(ranges) == 1:
                    selected = ranges[0]
            selection = self._selection(as_mod, element, selected)
            length = self._attr(as_mod, element, "AXNumberOfCharacters")
            box = self._editor_anchor(as_mod, element, selected, selection)
            if box is None:
                try:
                    loc = self._quartz.CGEventGetLocation(self._quartz.CGEventCreate(None))
                    box = (float(loc.x) + 16.0, float(loc.y) + 16.0, 24.0)
                except Exception:
                    box = (120.0, 120.0, 24.0)
            x, y, height = box
            if selection is None or selection[0] != selection[1]:
                # A live selection is still a focus target: stream appended text
                # through normal typing, without tracking or rewriting the selection.
                return self._generic_caret(token, role)
            return CaretInfo(True, x=int(round(x)), y=int(round(y)), height=int(round(height)),
                             token=token, control=str(role), selection=selection,
                             text_length=int(length) if isinstance(length, int) and length >= 0 else None)
        except Exception as exc:
            if token is not None:
                return self._generic_caret(token, role)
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
            ax, element = self._as, self._focus_element
            if element is not None and not ax.CFEqual(element, self._focused_element(ax)):
                raise InputError("输入目标已变化")
            # Post actual Unicode for every editor. AXSelectedText may claim
            # success without changing an Electron document. CGEvent Unicode
            # also keeps ASCII text literal instead of feeding the active IME.
            q = self._quartz
            for offset in range(0, len(text), 10):
                part = text[offset:offset + 10]
                units = len(part.encode("utf-16-le")) // 2
                for down in (True, False):
                    event = q.CGEventCreateKeyboardEvent(None, 0, down)
                    q.CGEventSetFlags(event, 0)
                    q.CGEventKeyboardSetUnicodeString(event, units, part)
                    q.CGEventPost(q.kCGHIDEventTap, event)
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
        import Quartz

        self.ns = ns
        self.quartz = Quartz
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
        # Ignore our Unicode/backspace events before their empty flags can
        # release held modifiers. Real stop keys can overlap every write.
        cg = event.CGEvent()
        injected = None
        if cg is not None:
            q = self.quartz
            if q.CGEventGetIntegerValueField(cg, q.kCGEventSourceUnixProcessID) == os.getpid():
                return
            injected = False
        flags = event.modifierFlags()
        for token, mask in self.modifiers.items():
            (self.press if flags & mask else self.release)(token, injected=injected)
        if kind == self.ns.NSEventTypeFlagsChanged:
            return
        text = event.charactersIgnoringModifiers() or ""
        token = {49: "space", 36: "enter", 76: "enter", 48: "tab", 53: "esc"}.get(event.keyCode())
        if not token and len(text) == 1 and 0xF704 <= ord(text) <= 0xF71B:
            token = f"f{ord(text) - 0xF703}"
        action = self.press if kind == self.ns.NSEventTypeKeyDown else self.release
        action(token or text.lower() or "other", injected=injected)
