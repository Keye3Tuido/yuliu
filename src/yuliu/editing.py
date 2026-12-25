"""Minimal-diff edits for an externally owned text field."""
from __future__ import annotations

from dataclasses import dataclass

# A runaway replacement must stop rather than spray Backspace keys.
MAX_BACKSPACES_PER_UPDATE = 80


@dataclass(frozen=True)
class EditPlan:
    backspaces: int
    text: str

    @property
    def empty(self) -> bool:
        return self.backspaces == 0 and self.text == ""


def compute_edit(current: str, desired: str) -> EditPlan:
    """Find the shortest suffix replacement that turns current into desired.

    The session owns only the text it inserted, so deleting more than that is
    never considered. Backspaces count Unicode code points, which matches how
    desktop text controls delete CJK characters and combining text units.
    """
    if current == desired:
        return EditPlan(0, "")
    prefix = 0
    limit = min(len(current), len(desired))
    while prefix < limit and current[prefix] == desired[prefix]:
        prefix += 1
    # Never split a UTF-16 surrogate pair with a shared-prefix boundary.
    if prefix and (
        (prefix < len(current) and 0xDC00 <= ord(current[prefix]) <= 0xDFFF)
        or (prefix < len(desired) and 0xDC00 <= ord(desired[prefix]) <= 0xDFFF)
    ):
        prefix -= 1
    return EditPlan(len(current) - prefix, desired[prefix:])
