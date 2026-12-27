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
    # An explicit selection veto always wins over fallback typing.
    selection_blocked: bool = False
    append_only: bool = False
    position_id: int | None = None  # Opaque UIA insertion point identity, not an offset.
    # UIA Character units are provider-defined, not UTF-16 offsets.
    character_index: int | None = None
    position_step: int = 0  # +1 advanced, -1 returned to the previous endpoint.
    transient: bool = False  # Focus provider is between controls; never inject.
    text_length: int | None = None  # AXNumberOfCharacters, never the text itself.

    @property
    def relative_caret(self) -> bool:
        return self.collapsed and self.insertion_index is None and self.position_id is not None

    @property
    def insertion_index(self) -> int | None:
        if self.selection is not None:
            return self.selection[0] if self.selection[0] == self.selection[1] else None
        return self.character_index if self.collapsed else None

    def units(self, text: str) -> int:
        return len(text) if self.selection is None else len(text.encode("utf-16-le")) // 2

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
