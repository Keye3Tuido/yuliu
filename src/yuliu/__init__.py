"""Yuliu — local streaming voice input."""

import sys

MACOS_VERSION = "0.4.4"
WINDOWS_VERSION = "0.4.4"
__version__ = WINDOWS_VERSION if sys.platform == "win32" else MACOS_VERSION
