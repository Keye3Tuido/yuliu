"""Choose the native input backend for this process."""
from __future__ import annotations

import sys

from .base import CaretInfo, InputError, SystemInput, UnsupportedInput


def get_system_input():
    if sys.platform == "win32":
        from .windows import WindowsInput
        return WindowsInput()
    if sys.platform == "darwin":
        from .macos import MacInput
        return MacInput()
    return UnsupportedInput()


__all__ = ["CaretInfo", "InputError", "SystemInput", "UnsupportedInput", "get_system_input"]
