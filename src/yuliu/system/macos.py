"""macOS input adapter using Accessibility (AX) for focus and pynput for typing.

This code path is implemented but requires a real macOS machine for release
verification. It deliberately fails closed when Accessibility is unavailable.
"""
from __future__ import annotations

import subprocess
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
            if bool(self._as.AXIsProcessTrusted()):
                return True, ""
        except Exception:
            pass
        return False, "需要在“系统设置 → 隐私与安全性 → 辅助功能”中授权语流"

    def prompt_permissions(self) -> None:
        if self._load():
            try:
                self._as.AXIsProcessTrustedWithOptions({"AXTrustedCheckOptionPrompt": True})
            except Exception:
                pass
        try:
            subprocess.Popen(
                ["open", "x-apple.systempreferences:com.apple.preference.security?Privacy_Accessibility"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        except Exception:
            pass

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
            result = as_mod.AXValueGetValue(value, value_type, None)
            if isinstance(result, tuple) and len(result) == 2:
                ok, typed = result
                return typed if ok else None
            return result
        except Exception:
            return None

    def _caret_box(self, as_mod: Any, element: Any) -> tuple[float, float, float] | None:
        """Use AXSelectedTextRange + AXBoundsForRange; return x, y, height."""
        selected = self._attr(as_mod, element, "AXSelectedTextRange")
        if selected is None:
            return None
        try:
            result = as_mod.AXUIElementCopyParameterizedAttributeValue(
                element, "AXBoundsForRange", selected, None
            )
            if not (isinstance(result, tuple) and len(result) == 2 and result[0] == 0):
                return None
            bounds = result[1]
            rect = self._typed_value(as_mod, bounds, "AXValueCGRectType")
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
            try:
                token = f"{id(element)}:{role}:{subrole}"
            except Exception:
                token = ""
            box = self._caret_box(as_mod, element)
            if box is None:
                # Best-effort visual anchor if bounds are unavailable.
                pos = self._typed_value(as_mod, self._attr(as_mod, element, "AXPosition"), "AXValueCGPointType")
                size = self._typed_value(as_mod, self._attr(as_mod, element, "AXSize"), "AXValueCGSizeType")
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
                             token=token, control=str(role))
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
