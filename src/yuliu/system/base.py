"""Platform input boundary: focused editability, caret point and text injection."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


class InputError(RuntimeError):
    pass


@dataclass(frozen=True)
class CaretInfo:
    editable: bool
    x: int = 0
    y: int = 0
    height: int = 24
    token: str = ""
    reason: str = ""
    secure: bool = False
    control: str = ""
    # UTF-16 offsets, never screen coordinates or the contents of the field.
    selection: tuple[int, int] | None = None
    # Some UIA providers can prove a single insertion point but not its offset.
    collapsed: bool = False

    @property
    def anchor(self) -> tuple[int, int]:
        return (self.x, self.y)


class SystemInput(Protocol):
    name: str

    def permissions_ok(self) -> tuple[bool, str]: ...
    def prompt_permissions(self) -> None: ...
    def get_caret(self) -> CaretInfo: ...
    def still_same(self, info: CaretInfo) -> bool: ...
    def type_text(self, text: str) -> None: ...
    def delete_backward(self, count: int) -> None: ...


class UnsupportedInput:
    name = "unsupported"

    def __init__(self, reason: str = "当前操作系统暂不支持输入注入"):
        self._reason = reason

    def permissions_ok(self) -> tuple[bool, str]:
        return False, self._reason

    def prompt_permissions(self) -> None:
        return

    def get_caret(self) -> CaretInfo:
        return CaretInfo(False, reason=self._reason)

    def still_same(self, info: CaretInfo) -> bool:
        return False

    def type_text(self, text: str) -> None:
        raise InputError(self._reason)

    def delete_backward(self, count: int) -> None:
        raise InputError(self._reason)
